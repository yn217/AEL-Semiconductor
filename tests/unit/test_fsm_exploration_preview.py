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

    def test_undefined_scope_is_unknown_not_candidate(self):
        spec = dict(snapshotId="S", profileId="P", version="v1", states=[], events=[], transitions=[])
        model = SimpleNamespace(snapshot_id="S", profile="P", by_kind={"VerificationObligation": []})
        for kwargs in (dict(snapshot_id="S", profile_id="", version="v1"), dict(snapshot_id=None, profile_id="P", version="v1")):
            self.assertEqual(preview_fsm(spec, model, **kwargs), dict(status="unknown", reason="SCOPE_UNDEFINED"))
        self.assertEqual(preview_fsm(None, model, snapshot_id="S", profile_id="P", version="v1"),
                         dict(status="unknown", reason="SCOPE_UNDEFINED"))

    def test_profile_mismatch_on_spec_or_model_is_stale(self):
        spec = dict(snapshotId="S", profileId="Q", version="v1", states=[], events=[], transitions=[])
        model = SimpleNamespace(snapshot_id="S", profile="P", by_kind={"VerificationObligation": []})
        self.assertEqual(preview_fsm(spec, model, snapshot_id="S", profile_id="P", version="v1")["reason"], "SCOPE_MISMATCH")
        spec["profileId"] = "P"
        model.profile = "Q"
        self.assertEqual(preview_fsm(spec, model, snapshot_id="S", profile_id="P", version="v1")["status"], "stale")
