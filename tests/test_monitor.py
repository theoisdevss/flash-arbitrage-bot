import unittest
from decimal import Decimal
from unittest.mock import patch

import monitor


class MonitorTests(unittest.TestCase):
    def test_raw_amount_uses_token_decimals(self):
        self.assertEqual(monitor.raw_amount(Decimal("10000"), 6), "10000000000")

    @patch("monitor.quote")
    def test_route_calculates_fee_and_gas(self, mocked_quote):
        mocked_quote.side_effect = [
            {"amount_out": "7000000000000000000", "gas_usd": "0.02"},
            {"amount_out": "10008000000", "gas_usd": "0.03"},
        ]
        route = {
            "name": "test",
            "token_in": "USDC",
            "token_mid": "WETH",
            "decimals_in": 6,
            "decimals_mid": 18,
        }
        result = monitor.run_route(route, Decimal("10000"), Decimal("5"))
        self.assertEqual(Decimal(result["flash_fee_estimate_usdc"]), Decimal("5"))
        self.assertEqual(Decimal(result["gas_estimate_usd"]), Decimal("0.05"))
        self.assertEqual(Decimal(result["net_estimate_usdc"]), Decimal("2.95"))
        self.assertEqual(result["status"], "positive_estimate_only")
        self.assertIn("not an atomic", result["quote_method"])


if __name__ == "__main__":
    unittest.main()
