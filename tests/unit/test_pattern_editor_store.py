from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sael.verification.pattern_editor_store import DraftConflict, process


class PatternStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pattern = dict(kind="VerificationPattern", id="VP-1", revision=1, profiles=["P"],
            requirements=["REQ"], stimulus=[dict(id="ST-01", event="edge", action="read", repeat=1)],
            expected=[dict(id="CP-01", stimulusRef="ST-01", timing="post", expected="empty",
                           observables=["empty"], obligationRefs=["OB"])])
        obligation = dict(id="OB", requirementId="REQ", profileId="P")
        self.model = SimpleNamespace(root=Path(self.tmp.name), snapshot_id="S", profile="P",
            records={"VP-1": self.pattern}, by_kind={"VerificationObligation": [obligation],
                                                    "Requirement": [dict(id="REQ")], "Trace": []})
        self.common = dict(snapshotId="S", profileId="P", patternId="VP-1", expectedRevision=1)

    def request(self, action="save", revision=0):
        return dict(self.common, action=action, storeRevision=revision, pattern=deepcopy(self.pattern),
                    origin=None, tbd={}, typedFields={})

    def test_preview_save_history_and_conflict(self):
        self.assertEqual(process(self.model, dict(self.common, action="load"))["revision"], 0)
        body = self.request("preview")
        body["pattern"]["expected"][0]["expected"] = "TBD"
        body["tbd"] = {"CP-01": ["expected"]}
        preview = process(self.model, body)
        self.assertIn("EXPECTED-TBD", [d["ruleId"] for d in preview["diagnostics"]])
        body["action"] = "save"
        self.assertEqual(process(self.model, body)["revision"], 1)
        self.assertEqual(self.pattern["expected"][0]["expected"], "empty")
        with self.assertRaises(DraftConflict):
            process(self.model, body)
        loaded = process(self.model, dict(self.common, action="load"))
        self.assertEqual(loaded["pattern"]["expected"][0]["expected"], "TBD")

    def test_scope_references_and_explicit_rebase(self):
        self.model.by_kind["Trace"] = [dict(id="TR", **{"from": dict(id="VP-1", fieldId="CP-01")})]
        body = self.request("preview")
        body["pattern"]["expected"] = []
        with self.assertRaises(ValueError):
            process(self.model, body)
        process(self.model, self.request())
        self.model.snapshot_id = "S2"
        self.common["snapshotId"] = "S2"
        loaded = process(self.model, dict(self.common, action="load"))
        self.assertTrue(loaded["stale"])
        self.assertEqual(loaded["savedSnapshotId"], "S")
        with self.assertRaises(DraftConflict):
            process(self.model, self.request(revision=1))
        self.assertEqual(process(self.model, self.request("rebase", 1))["revision"], 2)
        with self.assertRaises(DraftConflict):
            process(self.model, self.request("rebase", 2))

    def test_historical_evidence_prevents_checkpoint_removal(self):
        self.model.by_kind["EvidenceRun"] = [dict(id="RUN", results=[
            dict(patternId="VP-1", checkpointId="CP-01", status="pass"),
            dict(patternId="OTHER", checkpointId="CP-02", status="pass")])]
        body = self.request("preview")
        body["pattern"]["expected"] = []
        with self.assertRaisesRegex(ValueError, "EvidenceRun: RUN"):
            process(self.model, body)

    def test_registered_fifo_pattern_can_be_saved_without_changing_source(self):
        from sael.source.model_loader import load, RESOURCE_ROOT
        model = load(RESOURCE_ROOT / "examples/sync_fifo")
        pattern = model.records["VP-FIFO-003-03"]
        model.root = Path(self.tmp.name)
        request = dict(action="save", snapshotId=model.snapshot_id, profileId=model.profile,
                       patternId=pattern["id"], expectedRevision=pattern["revision"],
                       storeRevision=0, pattern=deepcopy(pattern), origin=None, tbd={}, typedFields={})
        result = process(model, request)
        self.assertEqual(result["diagnostics"], [])
        self.assertEqual(result["revision"], 1)

    def test_deleted_draft_ids_remain_reserved(self):
        body = self.request()
        row = dict(id="ST-02", event="edge", action="idle", repeat=1)
        body["pattern"]["stimulus"].append(row)
        process(self.model, body)
        body["storeRevision"] = 1
        body["pattern"]["stimulus"].pop()
        process(self.model, body)
        body["storeRevision"] = 2
        body["pattern"]["stimulus"].append(row)
        with self.assertRaises(ValueError):
            process(self.model, body)
        self.assertIn("ST-02", process(self.model, dict(self.common, action="load"))["issued"])


if __name__ == "__main__":
    unittest.main()
