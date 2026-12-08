"""Mock data must never be labelled live. Also: no invented ABI/addresses."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = os.path.join(os.path.dirname(__file__), "..")

# Real addresses documented in the field-check report — the only
# real addresses allowed anywhere in the repo.
ALLOWED_ADDRESSES = {
    "0x0873E89858D3B08da1B7Bd63a8846a12FfdB1356",  # warmup sponsor
    "0x78e4F60a08118F57b63f063bAC296cC38a4adA66",  # core sponsor
}


class TestMockLabelling(unittest.TestCase):
    def test_verify_evidence_source_is_mock(self):
        import tempfile
        from verify import run_verify
        with tempfile.TemporaryDirectory() as tmp:
            result = run_verify(live=False, out_dir=tmp)
            with open(result["evidence_file"], encoding="utf-8") as fh:
                blob = fh.read()
        self.assertEqual(result["source"], "mock")
        self.assertNotIn('"source": "live"', blob)

    def test_no_live_claim_in_mock_outputs(self):
        from sponsor import MockSponsor
        from verify import _fresh_mock
        s = _fresh_mock()
        self.assertEqual(s.snap.source, "mock")
        self.assertEqual(MockSponsor().snap.source, "mock")

    def test_no_invented_contract_addresses(self):
        """Every 0x-address in the repo must be one of the two
        documented sponsors, the mock reference-app labels, or a
        clearly mock placeholder."""
        pattern = re.compile(r"0x[0-9a-fA-F]{40}")
        bad = []
        for dirpath, _, files in os.walk(ROOT):
            if "evidence" in dirpath or ".git" in dirpath:
                continue
            for name in files:
                if name.endswith((".py", ".md", ".json", ".txt")):
                    path = os.path.join(dirpath, name)
                    with open(path, encoding="utf-8") as fh:
                        text = fh.read()
                    for m in pattern.finditer(text):
                        addr = m.group(0)
                        if addr not in ALLOWED_ADDRESSES and not (
                            addr.startswith("0xRefApp") or addr.startswith("0xOther")
                        ):
                            bad.append(f"{path}: {addr}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
