"""EXT-150-C: isolated host response (EXT-150-B) -> candidate validation -> run record."""
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import plugin_candidate as pc  # noqa: E402
import plugin_host as h  # noqa: E402

FIX = ROOT / "tests/fixtures/fake_plugin"
ENTRY = FIX / "fake_candidate_plugin.py"
CAP = "fake.analyze"
M = h.fixture_manifest(ENTRY, (CAP,))
TARGET = {"snapshotId": "SNAPSHOT-FIXTURE-1"}


def go(mode="ok", manifest=M, target=TARGET, root=FIX):
    return pc.run_fixture_and_record(manifest, root, CAP, target, {"mode": mode})


class T(unittest.TestCase):
    def test_normal_records_fixture_version_command_result(self):
        r = go()
        self.assertEqual(r["outcome"], "candidate")
        self.assertEqual(r["hostStatus"], "ok")
        self.assertEqual(r["fixture"], {"id": "ael.fixture.fake", "entry": "fake_candidate_plugin.py",
                                        "sha256": hashlib.sha256(ENTRY.read_bytes()).hexdigest()})
        self.assertEqual(r["targetVersion"], "1.0.0")
        self.assertEqual(r["command"]["method"], CAP)
        self.assertIn("isolated", r["scope"])
        c = r["candidate"]
        self.assertEqual((c["state"], c["approval"], c["pluginId"], c["pluginVersion"]),
                         ("candidate", None, "ael.fixture.fake", "1.0.0"))
        self.assertIsNone(r["rejection"])

    def test_bad_responses_rejected_with_code(self):
        for mode, code in {"wrong_version": "VERSION_MISMATCH", "wrong_snapshot": "SNAPSHOT_MISMATCH",
                           "bad_severity": "INVALID_VALUE", "direct_write": "UNKNOWN_FIELD",
                           "other_capability": "UNDECLARED_CAPABILITY"}.items():
            r = go(mode)
            self.assertEqual(r["outcome"], "rejected", mode)
            self.assertEqual(r["rejection"]["code"], code, mode)
            self.assertIsNone(r["candidate"])
            self.assertEqual(r["fixture"]["id"], "ael.fixture.fake")

    def test_host_failure_yields_no_candidate(self):
        r = go(manifest=dict(M, digest="0" * 64))
        self.assertEqual((r["outcome"], r["hostStatus"], r["rejection"]["code"]),
                         ("host_rejected", "rejected", "HOST_REJECTED"))
        self.assertIsNone(r["candidate"])

    def test_only_trusted_fixture_root_runs(self):
        outside = ROOT / "plugin_host.py"
        r = go(manifest=h.fixture_manifest(outside, (CAP,)))
        self.assertEqual(r["outcome"], "host_rejected")
        r = go(manifest=dict(M, entry="../plugin_host.py"))
        self.assertEqual(r["outcome"], "host_rejected")
        r = pc.run_fixture_and_record(M, FIX, "undeclared.cap", TARGET)
        self.assertEqual(r["outcome"], "host_rejected")
        self.assertIsNone(r["candidate"])

    def test_record_does_not_approve(self):
        r = go()
        self.assertIsNone(r["candidate"]["approval"])
        self.assertNotIn("approvedLinks", r)


if __name__ == "__main__":
    unittest.main()
