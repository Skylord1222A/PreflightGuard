"""Tests for receipt attribution: who paid, quota consumed, revert charges."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sponsor import MockSponsor, SponsorSnapshot, TxRequest, parse_receipt

APP = "0xRefApp0000000000000000000000000000000001"
SEL = "0x12345678"


class TestParseReceipt(unittest.TestCase):
    def test_sponsored_success_sponsor_pays(self):
        r = parse_receipt({"hash": "mock-tx-001", "status": 1, "gas_used": 70000,
                           "sponsored": True, "quota_before": 500000,
                           "quota_after": 430000})
        self.assertEqual(r["payer"], "sponsor")
        self.assertEqual(r["quota_consumed_gas"], 70000)
        self.assertEqual(r["status"], "success")

    def test_sponsored_revert_still_charges_sponsor(self):
        r = parse_receipt({"hash": "mock-tx-002", "status": 0, "gas_used": 80000,
                           "sponsored": True, "app_reverted": True,
                           "quota_before": 500000, "quota_after": 420000})
        self.assertEqual(r["payer"], "sponsor")
        self.assertEqual(r["status"], "reverted")
        self.assertEqual(r["quota_consumed_gas"], 80000)
        self.assertIn("NOT a vulnerability", r["reason"])

    def test_self_paid_sender_pays_no_quota(self):
        r = parse_receipt({"hash": "mock-tx-003", "status": 1, "gas_used": 50000,
                           "sponsored": False, "quota_before": 500000,
                           "quota_after": 500000})
        self.assertEqual(r["payer"], "sender")
        self.assertEqual(r["quota_consumed_gas"], 0)

    def test_rejected_before_broadcast_charges_nothing(self):
        r = parse_receipt({"hash": "mock-tx-004", "status": "rejected",
                           "gas_used": 0, "sponsored": True})
        self.assertEqual(r["payer"], "none")
        self.assertEqual(r["gas_used"], 0)


class TestMockSponsorFees(unittest.TestCase):
    def _sponsor(self):
        return MockSponsor(SponsorSnapshot(
            source="mock", allowed_targets={APP}, allowed_selectors={SEL}))

    def test_success_consumes_quota(self):
        s = self._sponsor()
        o = s.submit(TxRequest(sender="A", to=APP, selector=SEL, gas_limit=100_000),
                     gas_used=70000)
        self.assertEqual((o.status, o.payer, o.quota_consumed), ("success", "sponsor", 70000))
        self.assertEqual(s.snap.accounts["A"]["used"], 70000)

    def test_revert_consumes_quota(self):
        s = self._sponsor()
        o = s.submit(TxRequest(sender="A", to=APP, selector=SEL, gas_limit=100_000),
                     gas_used=80000, app_reverts=True)
        self.assertEqual((o.status, o.payer, o.quota_consumed), ("reverted", "sponsor", 80000))

    def test_rejected_consumes_nothing(self):
        s = self._sponsor()
        o = s.submit(TxRequest(sender="A", to=APP, selector="0xdeadbeef", gas_limit=100_000))
        self.assertEqual((o.status, o.payer, o.quota_consumed), ("rejected", "none", 0))
        self.assertEqual(s.snap.quota_used, 0)

    def test_self_paid_consumes_no_quota(self):
        s = self._sponsor()
        o = s.submit_self_paid(TxRequest(sender="A", to=APP, selector=SEL))
        self.assertEqual((o.payer, o.quota_consumed), ("sender", 0))
        self.assertEqual(s.snap.quota_used, 0)


if __name__ == "__main__":
    unittest.main()
