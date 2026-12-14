"""Read-only Base quote monitor with cross-DEX comparison. Never submits transactions."""
from __future__ import annotations

import json
import os
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
API = "https://aggregator-api.kyberswap.com/base/api/v1/routes"
CLIENT_ID = os.getenv("KYBER_CLIENT_ID", "flash-arbitrage-readonly")


def raw_amount(value: Decimal, decimals: int) -> str:
    return str(int(value * (Decimal(10) ** decimals)))


def quote(
    token_in: str,
    token_out: str,
    amount: str,
    included_source: str | None = None,
) -> dict[str, Any]:
    params = {"tokenIn": token_in, "tokenOut": token_out, "amountIn": amount}
    if included_source:
        # KyberSwap documents includedSources as a comma-separated DEX filter.
        params["includedSources"] = included_source
    response = None
    for attempt in range(3):
        # A small pacing delay avoids bursting the public quote endpoint.
        if attempt == 0:
            time.sleep(1.0)
        response = requests.get(
            API,
            params=params,
            headers={"X-Client-Id": CLIENT_ID},
            timeout=15,
        )
        status_code = getattr(response, "status_code", 200)
        if status_code not in (429, 500, 502, 503, 504) or attempt == 2:
            break
        retry_after = getattr(response, "headers", {}).get("Retry-After")
        try:
            delay = min(float(retry_after), 5.0) if retry_after else float(2 ** attempt)
        except (TypeError, ValueError):
            delay = float(2 ** attempt)
        time.sleep(delay)
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") not in (0, "0", None):
        raise RuntimeError(f"Kyber quote error: {payload}")
    data = payload.get("data") or {}
    summary = data.get("routeSummary") or {}
    amount_out = summary.get("amountOut") or data.get("amountOut")
    if amount_out is None:
        raise RuntimeError(f"Quote response missing amountOut: {payload}")
    sources: set[str] = set()

    def collect_sources(value: Any) -> None:
        if isinstance(value, dict):
            for key in ("exchange", "exchangeName", "dex"):
                candidate = value.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    sources.add(candidate.strip())
            for child in value.values():
                collect_sources(child)
        elif isinstance(value, list):
            for child in value:
                collect_sources(child)

    # Aggregator API v1 returns route; the legacy response used swaps.
    collect_sources(
        summary.get("route")
        or data.get("route")
        or summary.get("swaps")
        or data.get("swaps")
        or []
    )
    return {
        "amount_out": str(amount_out),
        "gas_usd": str(data.get("gasUsd") or summary.get("gasUsd") or "0"),
        "dex_sources": sorted(sources),
        "raw": payload,
    }


def run_route(route: dict[str, Any], principal: Decimal, fee_bps: Decimal) -> dict[str, Any]:
    d_in, d_mid = int(route["decimals_in"]), int(route["decimals_mid"])
    first = quote(route["token_in"], route["token_mid"], raw_amount(principal, d_in))
    mid_amount = Decimal(first["amount_out"]) / (Decimal(10) ** d_mid)
    second = quote(route["token_mid"], route["token_in"], first["amount_out"])
    final_amount = Decimal(second["amount_out"]) / (Decimal(10) ** d_in)
    fee = principal * fee_bps / Decimal(10000)
    gas = Decimal(first["gas_usd"]) + Decimal(second["gas_usd"])
    dex_sources = sorted(set(first.get("dex_sources", []) + second.get("dex_sources", [])))
    net = final_amount - principal - fee - gas
    return {
        "route": route["name"],
        "principal_usdc": str(principal),
        "intermediate_weth": str(mid_amount),
        "final_usdc": str(final_amount),
        "flash_fee_estimate_usdc": str(fee),
        "gas_estimate_usd": str(gas),
        "net_estimate_usdc": str(net),
        "net_return_percent": str(net / principal * 100),
        "status": "positive_estimate_only" if net > 0 else "not_profitable_after_estimated_costs",
        "quote_provider": "KyberSwap Aggregator (aggregated DEX liquidity)",
        "dex_sources": dex_sources,
        "leg1_dex_sources": sorted(first.get("dex_sources", [])),
        "leg2_dex_sources": sorted(second.get("dex_sources", [])),
        "source_signature": [
            sorted(first.get("dex_sources", [])),
            sorted(second.get("dex_sources", [])),
        ],
        "quote_method": "two sequential aggregate quotes; not an atomic flash-loan simulation",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def run_cross_dex_comparison(
    route: dict[str, Any],
    principal: Decimal,
    fee_bps: Decimal,
    sources: list[str],
) -> dict[str, Any]:
    """Compare buy-on-A / sell-on-B quotes with KyberSwap source filters.

    A source is accepted only when the returned route confirms that source.
    These sequential quotes are discovery estimates, not executable calldata
    or an atomic flash-loan simulation.
    """
    d_in, d_mid = int(route["decimals_in"]), int(route["decimals_mid"])
    principal_raw = raw_amount(principal, d_in)
    first_legs: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []

    for source in sources:
        try:
            result = quote(route["token_in"], route["token_mid"], principal_raw, source)
            actual = {item.lower() for item in result.get("dex_sources", [])}
            if source.lower() not in actual:
                raise RuntimeError(
                    f"Source filter not confirmed: requested {source}, returned "
                    f"{result.get('dex_sources', [])}"
                )
            first_legs[source] = result
        except (requests.RequestException, RuntimeError, KeyError, InvalidOperation) as exc:
            errors.append({"source": source, "leg": "buy", "error": str(exc)})

    comparisons: list[dict[str, Any]] = []
    fee = principal * fee_bps / Decimal(10000)
    for buy_source, first in first_legs.items():
        mid_amount = Decimal(first["amount_out"]) / (Decimal(10) ** d_mid)
        for sell_source in sources:
            if sell_source.lower() == buy_source.lower():
                continue
            try:
                second = quote(
                    route["token_mid"], route["token_in"], first["amount_out"], sell_source
                )
                actual = {item.lower() for item in second.get("dex_sources", [])}
                if sell_source.lower() not in actual:
                    raise RuntimeError(
                        f"Source filter not confirmed: requested {sell_source}, returned "
                        f"{second.get('dex_sources', [])}"
                    )
                final_amount = Decimal(second["amount_out"]) / (Decimal(10) ** d_in)
                gas = Decimal(first["gas_usd"]) + Decimal(second["gas_usd"])
                net = final_amount - principal - fee - gas
                comparisons.append({
                    "route": route["name"],
                    "buy_dex": buy_source,
                    "sell_dex": sell_source,
                    "principal_usdc": str(principal),
                    "intermediate_weth": str(mid_amount),
                    "final_usdc": str(final_amount),
                    "flash_fee_estimate_usdc": str(fee),
                    "gas_estimate_usd": str(gas),
                    "net_estimate_usdc": str(net),
                    "status": (
                        "positive_estimate_only" if net > 0
                        else "not_profitable_after_estimated_costs"
                    ),
                    "quote_method": (
                        "source-filtered sequential quotes; not an atomic flash-loan simulation"
                    ),
                    "quote_provider": "KyberSwap Aggregator",
                    "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
            except (requests.RequestException, RuntimeError, KeyError, InvalidOperation) as exc:
                errors.append({
                    "source": f"{buy_source}->{sell_source}",
                    "leg": "sell",
                    "error": str(exc),
                })

    comparisons.sort(key=lambda item: Decimal(item["net_estimate_usdc"]), reverse=True)
    return {
        "route": route["name"],
        "method": "cross_dex_source_filtered",
        "sources_requested": sources,
        "comparisons": comparisons,
        "errors": errors,
        "best_estimate": comparisons[0] if comparisons else None,
        "warning": (
            "Sequential API quotes are not atomic execution. Positive estimates are not "
            "proof of flash-loan profit; verify exact pools, calldata, liquidity, and gas "
            "with a pinned-block fork simulation."
        ),
    }



def run_triangle_route(route, intermediate, principal, fee_bps):
    """Read-only USDC -> intermediate -> WETH -> USDC quote estimate."""
    d_usdc = int(route["decimals_in"])
    d_weth = int(route["decimals_mid"])
    d_mid = int(intermediate["decimals"])
    usdc = route["token_in"]
    weth = route["token_mid"]
    mid = intermediate["address"]
    first = quote(usdc, mid, raw_amount(principal, d_usdc))
    second = quote(mid, weth, first["amount_out"])
    third = quote(weth, usdc, second["amount_out"])
    final_amount = Decimal(third["amount_out"]) / (Decimal(10) ** d_usdc)
    mid_amount = Decimal(first["amount_out"]) / (Decimal(10) ** d_mid)
    weth_amount = Decimal(second["amount_out"]) / (Decimal(10) ** d_weth)
    fee = principal * fee_bps / Decimal(10000)
    gas = sum((Decimal(x.get("gas_usd", "0")) for x in (first, second, third)), Decimal("0"))
    net = final_amount - principal - fee - gas
    return {
        "route": "USDC-" + intermediate["symbol"] + "-WETH-USDC",
        "path": ["USDC", intermediate["symbol"], "WETH", "USDC"],
        "intermediate_amount": str(mid_amount),
        "intermediate_symbol": intermediate["symbol"],
        "weth_amount": str(weth_amount),
        "final_usdc": str(final_amount),
        "flash_fee_estimate_usdc": str(fee),
        "gas_estimate_usd": str(gas),
        "net_estimate_usdc": str(net),
        "net_return_percent": str(net / principal * 100),
        "status": "positive_estimate_only" if net > 0 else "not_profitable_after_estimated_costs",
        "quote_provider": "KyberSwap Aggregator (aggregated DEX liquidity)",
        "dex_sources_by_leg": [first.get("dex_sources", []), second.get("dex_sources", []), third.get("dex_sources", [])],
        "quote_method": "three sequential aggregate quotes; not an atomic flash-loan simulation",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def main() -> int:
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    if config.get("simulation_only") is not True or config.get("execution_enabled") is not False:
        raise SystemExit("Safety check failed: this project must remain simulation-only.")
    principal = Decimal(str(config["principal_usdc"]))
    fee_bps = Decimal(str(config["flash_loan_fee_bps"]))
    results = []
    comparisons = []
    triangle_results = []
    sources = config.get("dex_sources", [])
    for route in config["routes"]:
        try:
            results.append(run_route(route, principal, fee_bps))
        except (requests.RequestException, RuntimeError, KeyError, InvalidOperation) as exc:
            results.append({"route": route.get("name", "unknown"), "status": "quote_error", "error": str(exc), "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        if sources:
            comparisons.append(run_cross_dex_comparison(route, principal, fee_bps, sources))
        for intermediate in config.get("triangle_intermediates", []):
            try:
                triangle_results.append(run_triangle_route(route, intermediate, principal, fee_bps))
            except (requests.RequestException, RuntimeError, KeyError, InvalidOperation) as exc:
                triangle_results.append({"route": "USDC-" + intermediate.get("symbol", "unknown") + "-WETH-USDC", "status": "quote_error", "error": str(exc), "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    output = {
        "network": config["network"],
        "simulation_only": True,
        "execution_enabled": False,
        "results": results,
        "cross_dex_comparisons": comparisons,
        "triangle_comparisons": triangle_results,
    }
    print(json.dumps(output, indent=2))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
