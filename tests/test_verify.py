"""Tests for the boundary-verification runner (families A, B, C)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from verify import run_family_a, run_family_b, run_family_c, run_verify, _fresh_mock
from live import LiveNotReadyError


class TestVerifyMock(unittest.TestCase):
    def test_all_families_pass_in_mock(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_verify(live=False, out_dir=tmp)
            # Evidence file exists and is labelled mock throughout.
            with open(result["evidence_file"], encoding="utf-8") as fh:
                evidence = json.load(fh)
        self.assertTrue(result["all_passed"])
        self.assertEqual(result["source"], "mock")
        self.assertEqual(result["passed"], result["total"])
        self.assertEqual(result["total"], 9)  # A1-A5 + B1-B3 + C
        self.assertEqual(evidence["source"], "mock")

    def test_family_a_rejects_without_consuming_quota(self):
        cases = run_family_a(_fresh_mock())
        self.assertEqual(len(cases), 5)
        self.assertTrue(all(c["passed"] for c in cases))
        self.assertTrue(all("delta=0" in c["detail"] or "A delta=0" in c["detail"]
                            for c in cases))

    def test_family_b_revert_is_expected_not_vulnerability(self):
        cases = run_family_b(_fresh_mock())
        self.assertEqual(len(cases), 3)
        self.assertTrue(all(c["passed"] for c in cases))
        self.assertIn("NOT a vulnerability", cases[0]["detail"])

    def test_family_c_at_most_one_approved(self):
        cases = run_family_c(_fresh_mock())
        self.assertEqual(len(cases), 1)
        self.assertTrue(cases[0]["passed"])
        self.assertIn("Approved=1", cases[0]["detail"])

    def test_live_verify_blocks_without_rpc_or_keys(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"PHAROS_RPC_URL": ""}):
            with self.assertRaises(LiveNotReadyError):
                run_verify(live=True, out_dir=tempfile.mkdtemp())


if __name__ == "__main__":
    unittest.main()
