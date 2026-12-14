import unittest
from decimal import Decimal
from unittest.mock import patch

import monitor


class MonitorTests(unittest.TestCase):
    def test_raw_amount_uses_token_decimals(self):
        self.assertEqual(monitor.raw_amount(Decimal("10000"), 6), "10000000000")

    @patch("monitor.requests.get")
    def test_quote_reads_aggregator_v1_route_sources(self, mocked_get):
        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "code": 0,
                    "data": {
                        "routeSummary": {
                            "amountOut": "12345",
                            "route": [[{"exchange": "uniswapv3", "poolType": "univ3"}]],
                        },
                        "gasUsd": "0.12",
                    },
                }

        mocked_get.return_value = Response()
        result = monitor.quote("USDC", "WETH", "1000")
        self.assertEqual(result["amount_out"], "12345")
        self.assertEqual(result["dex_sources"], ["uniswapv3"])
        self.assertEqual(result["gas_usd"], "0.12")

    @patch("monitor.quote")
    def test_route_calculates_fee_and_gas(self, mocked_quote):
        mocked_quote.side_effect = [
            {"amount_out": "7000000000000000000", "gas_usd": "0.02", "dex_sources": ["uniswapv3"]},
            {"amount_out": "10008000000", "gas_usd": "0.03", "dex_sources": ["aerodrome-cl"]},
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
        self.assertEqual(result["source_signature"], [["uniswapv3"], ["aerodrome-cl"]])
        self.assertIn("not an atomic", result["quote_method"])

    @patch("monitor.quote")
    def test_cross_dex_compares_only_distinct_confirmed_sources(self, mocked_quote):
        mocked_quote.side_effect = [
            {"amount_out": "7000000000000000000", "gas_usd": "0.02", "dex_sources": ["uniswapv3"]},
            {"amount_out": "10010000000", "gas_usd": "0.03", "dex_sources": ["aerodrome-cl"]},
            {"amount_out": "6990000000000000000", "gas_usd": "0.02", "dex_sources": ["aerodrome-cl"]},
            {"amount_out": "9990000000", "gas_usd": "0.03", "dex_sources": ["uniswapv3"]},
        ]
        route = {
            "name": "test",
            "token_in": "USDC",
            "token_mid": "WETH",
            "decimals_in": 6,
            "decimals_mid": 18,
        }
        result = monitor.run_cross_dex_comparison(
            route, Decimal("10000"), Decimal("5"), ["uniswapv3", "aerodrome-cl"]
        )
        self.assertEqual(len(result["comparisons"]), 2)
        self.assertEqual(
            {(x["buy_dex"], x["sell_dex"]) for x in result["comparisons"]},
            {("uniswapv3", "aerodrome-cl"), ("aerodrome-cl", "uniswapv3")},
        )
        self.assertEqual(mocked_quote.call_count, 4)
        self.assertIn("not atomic", result["warning"])

    @patch("monitor.quote")
    def test_cross_dex_rejects_unconfirmed_source_filter(self, mocked_quote):
        mocked_quote.return_value = {
            "amount_out": "7000000000000000000",
            "gas_usd": "0",
            "dex_sources": ["some-other-dex"],
        }
        route = {
            "name": "test",
            "token_in": "USDC",
            "token_mid": "WETH",
            "decimals_in": 6,
            "decimals_mid": 18,
        }
        result = monitor.run_cross_dex_comparison(
            route, Decimal("10000"), Decimal("5"), ["uniswapv3", "aerodrome-cl"]
        )
        self.assertEqual(result["comparisons"], [])
        self.assertEqual(len(result["errors"]), 2)


    @patch("monitor.quote")
    def test_triangle_route_calculates_all_three_legs_and_costs(self, mocked_quote):
        mocked_quote.side_effect = [
            {"amount_out": "9990000000000000000000", "gas_usd": "0.01", "dex_sources": ["uniswapv3"]},
            {"amount_out": "7000000000000000000", "gas_usd": "0.02", "dex_sources": ["aerodrome-cl"]},
            {"amount_out": "10010000000", "gas_usd": "0.03", "dex_sources": ["pancake-v3"]},
        ]
        route = {
            "name": "USDC-WETH-USDC",
            "token_in": "USDC",
            "token_mid": "WETH",
            "decimals_in": 6,
            "decimals_mid": 18,
        }
        intermediate = {
            "symbol": "DAI",
            "address": "DAI",
            "decimals": 18,
        }
        result = monitor.run_triangle_route(
            route, intermediate, Decimal("10000"), Decimal("5")
        )
        self.assertEqual(mocked_quote.call_count, 3)
        self.assertEqual(result["path"], ["USDC", "DAI", "WETH", "USDC"])
        self.assertEqual(Decimal(result["flash_fee_estimate_usdc"]), Decimal("5"))
        self.assertEqual(Decimal(result["gas_estimate_usd"]), Decimal("0.06"))
        self.assertEqual(Decimal(result["final_usdc"]), Decimal("10010"))
        self.assertEqual(Decimal(result["net_estimate_usdc"]), Decimal("4.94"))
        self.assertIn("not an atomic", result["quote_method"])



    @patch("monitor.time.sleep")
    @patch("monitor.requests.get")
    def test_quote_retries_rate_limit(self, mocked_get, mocked_sleep):
        class RateLimited:
            status_code = 429
            headers = {"Retry-After": "0"}

            def raise_for_status(self):
                raise AssertionError("429 response should be retried before raising")

        class Response:
            status_code = 200
            headers = {}

            def raise_for_status(self):
                pass

            def json(self):
                return {"code": 0, "data": {"routeSummary": {"amountOut": "123"}, "gasUsd": "0"}}

        mocked_get.side_effect = [RateLimited(), Response()]
        result = monitor.quote("USDC", "DAI", "100")
        self.assertEqual(result["amount_out"], "123")
        self.assertEqual(mocked_get.call_count, 2)
        mocked_sleep.assert_any_call(1.0)



if __name__ == "__main__":
    unittest.main()
