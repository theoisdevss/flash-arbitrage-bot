"""Repeatability check for the aggregate USDC/WETH quote estimate.

This is discovery-only: each sample consists of two sequential aggregator quotes,
not one atomic flash-loan transaction.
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
    ordered = sorted(nets)
    median = statistics.median(ordered)
    return {
        "network": config["network"],
        "simulation_only": True,
        "execution_enabled": False,
        "route": route["name"],
        "principal_usdc": str(principal),
        "sample_count": samples,
        "positive_samples": positives,
        "min_net_estimate_usdc": str(min(nets)),
        "median_net_estimate_usdc": str(median),
        "max_net_estimate_usdc": str(max(nets)),
        "spread_usdc": str(max(nets) - min(nets)),
        "repeatable_positive_estimate": positives == samples,
        "classification": (
            "repeatable_positive_estimate_only" if positives == samples
            else "not_repeatably_positive"
        ),
        "samples": observations,
        "warning": (
            "Repeated sequential KyberSwap aggregate quotes do not prove executable "
            "profit. They may route through different pools/DEXs between legs or samples. "
            "No atomic flash-loan execution, pinned-block fork, or transaction is performed."
        ),
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
