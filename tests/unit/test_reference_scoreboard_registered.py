import unittest
from sael.verification.reference_scoreboard import evaluate_events

class RegisteredMatchingTest(unittest.TestCase):
    def test_registered_events_and_scope(self):
        def e(kind, time, **kw):
            return dict(kind=kind, time=time, snapshotId="S", profileId="P", runId="R", **kw)
        model = dict(runId="R", policy=dict(resetRule="flush", fieldRules={"v": {"metric": "exact"}}), events=[
            e("accept", 1, key="a", fields={"v": 2}, origin="spec", sourceRefs=["REQ-1"]),
            e("response", 2, key="a", fields={"v": 3}, ref="A"),
            e("response", 3, key="a", fields={"v": 3}, ref="B")])
        result = evaluate_events(model, "S", "P")
        self.assertEqual([r["classification"] for r in result["results"]], ["value_mismatch", "duplicate"])
        with self.assertRaises(ValueError):
            evaluate_events(model, "S", "other")
        model["events"][0]["origin"] = "dut"
        with self.assertRaises(ValueError):
            evaluate_events(model, "S", "P")
