"""Mock data must never be labelled live. Also: no invented ABI/addresses."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = os.path.join(os.path.dirname(__file__), "..")

# Real addresses verified in the field checks and the live Atlantic
# run — the only real addresses allowed anywhere in the repo.
ALLOWED_ADDRESSES = {
    "0x0873E89858D3B08da1B7Bd63a8846a12FfdB1356",  # warmup sponsor
    "0x78e4F60a08118F57b63f063bAC296cC38a4adA66",  # core sponsor / targeted sponsor
    "0xfa219F1493D5ee63cEbC266327E40F0A299D431B",  # ChallengeSponsor
    "0x8C8bd92385A2945b1C9Dc3e6E33b4b24E09c0983",  # reference app
    "0x6971878D08a820dCd2ac83a879752788aDE4F6C5",  # sponsor registry
    "0x69De4916F05Bc6b550079D2fC656a71C45483d43",  # account A
    "0xf69Be2Ad0957444c4c678aBaAd7B8A8f64e28100",  # account B
    "0x54545BE54ac1F603f5232c135bbeF4228DFFC8CB",  # account C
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
        """Every standalone 0x-address must be one of the verified
        Atlantic addresses, a mock reference-app label, or a clearly
        mock placeholder. Hex substrings of tx hashes and ABI words
        are not addresses."""
        pattern = re.compile(r"0x[0-9a-fA-F]{40}(?![0-9a-fA-F])")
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
