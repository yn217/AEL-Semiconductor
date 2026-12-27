import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import power_contract as power
from unit.test_power_contract_model import bundle, ANCHORS, INSTANCES


class PowerReferenceScopeTests(unittest.TestCase):
    def test_stale_state_does_not_resolve_current_transition(self):
        records = bundle()
        records[2]["snapshotId"] = "OLD"
        findings = power.check_bundle(records, "SNAP1", "PROF1", ANCHORS, INSTANCES)
        self.assertIn("SNAPSHOT_MISMATCH", [f["code"] for f in findings])
        self.assertTrue(any(f["code"] == "DANGLING_REF" and f.get("ref") == "PS-OFF" for f in findings))

    def test_stale_transition_is_not_checked_as_current(self):
        records = bundle()
        records[3]["profileId"] = "OTHER"
        records[3]["to"] = "MISSING"
        findings = power.check_bundle(records, "SNAP1", "PROF1", ANCHORS, INSTANCES)
        self.assertEqual([f["code"] for f in findings], ["PROFILE_MISMATCH"])
