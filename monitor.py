"""Read-only sequential quote monitor for Base. Never submits transactions."""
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


def quote(token_in: str, token_out: str, amount: str) -> dict[str, Any]:
    response = requests.get(
        API,
        params={"tokenIn": token_in, "tokenOut": token_out, "amountIn": amount},
        headers={"X-Client-Id": CLIENT_ID},
        timeout=25,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") not in (0, "0", None):
        raise RuntimeError(f"Kyber quote error: {payload}")
    data = payload.get("data") or {}
    summary = data.get("routeSummary") or {}
    amount_out = summary.get("amountOut") or data.get("amountOut")
    if amount_out is None:
        raise RuntimeError(f"Quote response missing amountOut: {payload}")
    sources = set()
    def collect_sources(value: Any) -> None:
        if isinstance(value, dict):
            for key in ("exchange", "exchangeName", "dex", "poolType"):
                candidate = value.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    sources.add(candidate.strip())
            for child in value.values():
                collect_sources(child)
        elif isinstance(value, list):
            for child in value:
                collect_sources(child)
    collect_sources(summary.get("swaps") or data.get("swaps") or [])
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
        "quote_method": "two sequential aggregate quotes; not an atomic flash-loan simulation",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def main() -> int:
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    if config.get("simulation_only") is not True or config.get("execution_enabled") is not False:
        raise SystemExit("Safety check failed: this project must remain simulation-only.")
    principal = Decimal(str(config["principal_usdc"]))
    fee_bps = Decimal(str(config["flash_loan_fee_bps"]))
    results = []
    for route in config["routes"]:
        try:
            results.append(run_route(route, principal, fee_bps))
        except (requests.RequestException, RuntimeError, KeyError, InvalidOperation) as exc:
            results.append({"route": route.get("name", "unknown"), "status": "quote_error", "error": str(exc), "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    output = {"network": config["network"], "simulation_only": True, "results": results}
    print(json.dumps(output, indent=2))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
