"""Tests for the pre-broadcast guard (check): every rule, approve and reject."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sponsor import SponsorSnapshot, TxRequest, check_tx

APP = "0xRefApp0000000000000000000000000000000001"
OTHER = "0xOther0000000000000000000000000000000002"
SEL = "0x12345678"
WRONG_SEL = "0xdeadbeef"


def snap(**over):
    base = dict(
        sponsor="mock-sponsor", source="mock", activated=True,
        quota_total=1_000_000, quota_used=0,
        accounts={"A": {"total": 500_000, "used": 0},
                  "B": {"total": 500_000, "used": 0},
                  "C": {"total": 0, "used": 0}},
        allowed_targets={APP}, allowed_selectors={SEL},
        gas_cap=500_000, per_period_cap=1_000_000,
    )
    base.update(over)
    return SponsorSnapshot(**base)


def tx(**over):
    base = dict(sender="A", to=APP, selector=SEL, value=0, gas_limit=100_000)
    base.update(over)
    return TxRequest(**base)


class TestCheckApprove(unittest.TestCase):
    def test_clean_tx_approves_and_sponsor_pays(self):
        d = check_tx(tx(), snap())
        self.assertEqual(d.decision, "APPROVE")
        self.assertEqual(d.payer_if_sent, "sponsor")
        self.assertEqual(d.estimated_quota_cost, 100_000)

    def test_b_control_tx_approves(self):
        d = check_tx(tx(sender="B"), snap())
        self.assertEqual(d.decision, "APPROVE")


class TestCheckReject(unittest.TestCase):
    def test_not_activated(self):
        d = check_tx(tx(), snap(activated=False))
        self.assertEqual(d.decision, "REJECT")
        self.assertEqual(d.payer_if_sent, "none")
        self.assertIn("not activated", " ".join(d.reasons))

    def test_expired(self):
        d = check_tx(tx(), snap(expired=True))
        self.assertEqual(d.decision, "REJECT")

    def test_quota_exhausted(self):
        d = check_tx(tx(), snap(quota_used=1_000_000))
        self.assertEqual(d.decision, "REJECT")

    def test_zero_quota_account_c(self):
        d = check_tx(tx(sender="C"), snap())
        self.assertEqual(d.decision, "REJECT")

    def test_wrong_target(self):
        d = check_tx(tx(to=OTHER), snap())
        self.assertEqual(d.decision, "REJECT")

    def test_wrong_selector(self):
        d = check_tx(tx(selector=WRONG_SEL), snap())
        self.assertEqual(d.decision, "REJECT")

    def test_nonzero_value(self):
        d = check_tx(tx(value=1), snap())
        self.assertEqual(d.decision, "REJECT")

    def test_gas_over_cap(self):
        d = check_tx(tx(gas_limit=600_000), snap())
        self.assertEqual(d.decision, "REJECT")
        self.assertIn("gas cap", " ".join(d.reasons))

    def test_gas_over_account_quota(self):
        s = snap(accounts={"A": {"total": 50_000, "used": 0},
                           "B": {"total": 500_000, "used": 0},
                           "C": {"total": 0, "used": 0}})
        d = check_tx(tx(gas_limit=100_000), s)
        self.assertEqual(d.decision, "REJECT")

    def test_payerdata_impersonation(self):
        d = check_tx(tx(sender="C", payer_data="A"), snap())
        self.assertEqual(d.decision, "REJECT")


if __name__ == "__main__":
    unittest.main()
