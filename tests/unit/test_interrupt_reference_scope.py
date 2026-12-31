import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import interrupt_model as model
from unit.test_interrupt_contract_model import source, route


class InterruptReferenceScopeTests(unittest.TestCase):
    def test_route_and_source_cannot_cross_instance(self):
        findings = model.check_set([source(), dict(route(), instancePath=["other"])],
                                   snapshot_id="S1", profile_id="P1", anchor_ids={"ANC-1"})
        self.assertTrue({"ROUTE_INSTANCE_MISMATCH", "SOURCE_INSTANCE_MISMATCH"}
                        <= {f["code"] for f in findings})

    def test_foreign_route_cannot_resolve_current_source(self):
        records = [source(), dict(route(), profileId="OTHER")]
        findings = model.check_set(records, snapshot_id="S1", profile_id="P1", anchor_ids={"ANC-1"})
        self.assertIn("PROFILE_MISMATCH", [f["code"] for f in findings])
        self.assertIn("ROUTE_REF_UNRESOLVED", [f["code"] for f in findings])

    def test_foreign_source_cannot_resolve_current_route(self):
        records = [dict(source(), snapshotId="S2"), route()]
        findings = model.check_set(records, snapshot_id="S1", profile_id="P1", anchor_ids={"ANC-1"})
        self.assertIn("SOURCE_REF_UNRESOLVED", [f["code"] for f in findings])
