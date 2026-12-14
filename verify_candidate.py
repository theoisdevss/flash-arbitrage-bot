"""Strict repeatability check for read-only aggregate USDC/WETH quotes.

A positive estimate is only a discovery signal. This verifier additionally
requires the same observed DEX-source signature across all samples before it
labels estimates repeatable. It still cannot prove identical pools, block
state, calldata, or atomic flash-loan profitability.
"""
from __future__ import annotations

import json
import statistics
from decimal import Decimal
from pathlib import Path

from monitor import run_route


def verify(config_path: str = "config.json", samples: int = 3) -> dict:
    if samples < 2:
        raise ValueError("At least two samples are required for a repeatability check.")
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    if config.get("simulation_only") is not True or config.get("execution_enabled") is not False:
        raise SystemExit("Safety check failed: verification must remain simulation-only.")

    principal = Decimal(str(config["principal_usdc"]))
    fee_bps = Decimal(str(config["flash_loan_fee_bps"]))
    route = next(r for r in config["routes"] if r["name"] == "USDC-WETH-USDC")
    observations = [run_route(route, principal, fee_bps) for _ in range(samples)]
    nets = [Decimal(x["net_estimate_usdc"]) for x in observations]
    positives = sum(value > 0 for value in nets)
    signatures = [
        json.dumps(x.get("source_signature", [[], []]), separators=(",", ":"), sort_keys=True)
        for x in observations
    ]
    nonempty_signatures = all(json.loads(signature) != [[], []] for signature in signatures)
    same_signature = len(set(signatures)) == 1 and nonempty_signatures
    all_positive = positives == samples
    ordered = sorted(nets)

    if not all_positive:
        classification = "not_repeatably_positive"
    elif not same_signature:
        classification = "positive_but_source_route_varies_or_unknown"
    else:
        classification = "repeatable_positive_same_source_estimate_only"

    return {
        "network": config["network"],
        "simulation_only": True,
        "execution_enabled": False,
        "route": route["name"],
        "principal_usdc": str(principal),
        "sample_count": samples,
        "positive_samples": positives,
        "min_net_estimate_usdc": str(min(nets)),
        "median_net_estimate_usdc": str(statistics.median(ordered)),
        "max_net_estimate_usdc": str(max(nets)),
        "spread_usdc": str(max(nets) - min(nets)),
        "all_samples_positive": all_positive,
        "same_observed_source_signature": same_signature,
        "source_signatures": [json.loads(signature) for signature in signatures],
        "repeatable_positive_estimate": all_positive and same_signature,
        "classification": classification,
        "samples": observations,
        "warning": (
            "DEX-source signatures are coarse labels, not pool identities. Samples are "
            "sequential aggregate quotes and may observe different blocks, pools, liquidity, "
            "or prices. This is not atomic execution, a pinned-block fork test, or proof "
            "of executable flash-loan profit; repeated quotes do not prove executable profit. "
            "Never use this result to authorize a trade."
        ),
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
