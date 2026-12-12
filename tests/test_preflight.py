import unittest
from unittest.mock import patch
import preflight

class PreflightTests(unittest.TestCase):
    @patch("preflight.rpc")
    @patch("preflight.quote")
    def test_mainnet_preflight_never_marks_execution_ready(self, q, rpc):
        rpc.side_effect=[
            hex(8453),
            {"number":hex(123),"hash":"0xabc"},
            "0x6000",
            "0x6000",
        ]
        q.side_effect=[{"amountOut":"123"},{"amountOut":"456"}]
        with patch("builtins.print") as out:
            self.assertEqual(preflight.main(),0)
        import json
        report=json.loads(out.call_args.args[0])
        self.assertFalse(report["ready_for_live_execution"])
        self.assertFalse(report["checks"]["atomic_flashloan_simulation"]["ok"])
        self.assertFalse(report["checks"]["execution_safety"]["ok"])
        self.assertFalse(report["transactions_sent"])

    @patch("preflight.rpc", side_effect=[hex(1)])
    def test_wrong_chain_fails(self, rpc):
        with patch("builtins.print"):
            self.assertEqual(preflight.main(),1)

if __name__=="__main__": unittest.main()
