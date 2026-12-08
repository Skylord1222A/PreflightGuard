"""Tests for quota snapshots and warnings."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sponsor import SponsorSnapshot, quota_warnings


class TestQuotaWarnings(unittest.TestCase):
    def test_healthy_pool_no_warning(self):
        s = SponsorSnapshot(source="mock", quota_total=1_000_000, quota_used=100_000)
        self.assertEqual(quota_warnings(s), [])

    def test_below_20_percent_warns(self):
        s = SponsorSnapshot(source="mock", quota_total=1_000_000, quota_used=850_000)
        w = quota_warnings(s)
        self.assertEqual(len(w), 1)
        self.assertIn("15.0%", w[0])

    def test_exactly_20_percent_no_warning(self):
        s = SponsorSnapshot(source="mock", quota_total=1_000_000, quota_used=800_000)
        self.assertEqual(quota_warnings(s), [])

    def test_exhausted_is_critical(self):
        s = SponsorSnapshot(source="mock", quota_total=1_000_000, quota_used=1_000_000)
        w = quota_warnings(s)
        self.assertTrue(any("CRITICAL" in x for x in w))
        self.assertEqual(s.quota_remaining, 0)

    def test_remaining_math(self):
        s = SponsorSnapshot(source="mock", quota_total=500_000, quota_used=200_000)
        self.assertEqual(s.quota_remaining, 300_000)
        self.assertEqual(s.account_remaining("A"), 500_000)


if __name__ == "__main__":
    unittest.main()
