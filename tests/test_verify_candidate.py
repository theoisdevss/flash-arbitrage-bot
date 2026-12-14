import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import verify_candidate


class RepeatabilityTests(unittest.TestCase):
    def _config(self, directory):
        path = Path(directory) / "config.json"
        path.write_text(json.dumps({
            "network": "base",
            "principal_usdc": 10000,
            "flash_loan_fee_bps": 5,
            "simulation_only": True,
            "execution_enabled": False,
            "routes": [{
                "name": "USDC-WETH-USDC",
                "token_in": "USDC",
                "token_mid": "WETH",
                "decimals_in": 6,
                "decimals_mid": 18
            }]
        }), encoding="utf-8")
        return str(path)

    @patch("verify_candidate.run_route")
    def test_requires_all_samples_positive_to_classify_repeatable(self, mocked):
        mocked.side_effect = [
            {"net_estimate_usdc": "2", "timestamp_utc": "t1"},
            {"net_estimate_usdc": "-1", "timestamp_utc": "t2"},
            {"net_estimate_usdc": "3", "timestamp_utc": "t3"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = verify_candidate.verify(self._config(directory), samples=3)
        self.assertEqual(result["positive_samples"], 2)
        self.assertFalse(result["repeatable_positive_estimate"])
        self.assertEqual(result["classification"], "not_repeatably_positive")
        self.assertEqual(Decimal(result["min_net_estimate_usdc"]), Decimal("-1"))

    @patch("verify_candidate.run_route")
    def test_all_positive_samples_are_still_estimates_only(self, mocked):
        mocked.side_effect = [
            {"net_estimate_usdc": "2", "source_signature": [["uniswapv3"], ["pancake-v3"]]},
            {"net_estimate_usdc": "4", "source_signature": [["uniswapv3"], ["pancake-v3"]]},
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = verify_candidate.verify(self._config(directory), samples=2)
        self.assertTrue(result["repeatable_positive_estimate"])
        self.assertIn("do not prove executable profit", result["warning"])


    @patch("verify_candidate.run_route")
    def test_positive_samples_with_different_sources_are_not_repeatable(self, mocked):
        mocked.side_effect = [
            {"net_estimate_usdc": "2", "source_signature": [["uniswapv3"], ["pancake-v3"]]},
            {"net_estimate_usdc": "3", "source_signature": [["aerodrome-cl"], ["pancake-v3"]]},
        ]
        with tempfile.TemporaryDirectory() as directory:
            result = verify_candidate.verify(self._config(directory), samples=2)
        self.assertEqual(result["positive_samples"], 2)
        self.assertFalse(result["repeatable_positive_estimate"])
        self.assertEqual(
            result["classification"],
            "positive_but_source_route_varies_or_unknown",
        )

    def test_rejects_single_sample(self):
        with self.assertRaises(ValueError):
            verify_candidate.verify(samples=1)


if __name__ == "__main__":
    unittest.main()
