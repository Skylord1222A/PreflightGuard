"""Tests for the pre-sign gas-bloat guard."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sponsor import check_gas_bloat, recommended_gas_limit

MAX_FEE = 10 * 10**9  # 10 gwei, the live run's maxFeePerGas


class TestGasBloat(unittest.TestCase):
    def test_bloat_rejected_and_sane_limit_passes(self):
        blocked = check_gas_bloat(34_000, 300_000, MAX_FEE)
        self.assertEqual(blocked["decision"], "REJECT")
        self.assertEqual(blocked["estimated_gas"], 34_000)
        self.assertEqual(blocked["requested_gas_limit"], 300_000)
        self.assertGreater(blocked["extra_reserve_wei"], 0)
        reasons = " ".join(blocked["reasons"])
        self.assertIn("34000", reasons)
        self.assertIn("300000", reasons)

        sane = check_gas_bloat(34_000, recommended_gas_limit(34_000), MAX_FEE)
        self.assertEqual(sane["decision"], "APPROVE")
        self.assertEqual(sane["extra_reserve_wei"], 0)


if __name__ == "__main__":
    unittest.main()
