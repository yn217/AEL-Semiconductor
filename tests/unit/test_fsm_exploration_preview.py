import unittest
from types import SimpleNamespace
from sael.analysis.fsm_exploration_preview import preview_fsm


class FsmPreviewTests(unittest.TestCase):
    def test_scoped_registration_and_stale_obligation(self):
        spec = dict(snapshotId="S", profileId="P", version="v1",
                    states=[dict(id="IDLE"), dict(id="RUN")], events=["start"],
                    transitions=[dict(id="T", event="start", to="RUN", sourceAnchors=["A"],
                                      **{"from":"IDLE"})], roles=dict(start=["start"]))
        model = SimpleNamespace(snapshot_id="S", profile="P", by_kind={
            "VerificationObligation":[dict(id="OLD", profileId="P", snapshotId="old")]})
        result = preview_fsm(spec, model, snapshot_id="S", profile_id="P", version="v1", limit=2)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["rejectedObligationIds"], ["OLD"])
        self.assertFalse(result["verified"])
        self.assertTrue(result["exploration"]["axesNotDeclared"])
        self.assertEqual(preview_fsm(spec, model, snapshot_id="S", profile_id="P", version="v2")["status"], "stale")
