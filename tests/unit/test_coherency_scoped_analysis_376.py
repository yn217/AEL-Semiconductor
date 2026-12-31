import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sael.core.coherency_scoped_analysis_376 import analyze_scoped


MODEL = dict(snapshotId="s", profileId="p", protocolRef="P", lineBytes=64,
             orderingModelRef="O", stateRefs=[dict(id="W", permission="write")],
             invariants=[dict(id="I", kind="single_writer", adopted=True)])
ROW = dict(snapshotId="s", profileId="p", instancePath="top.a", lineRef="L",
           agentRef="a", stateRef="W")


class ScopedAnalysisTest(unittest.TestCase):
    def test_same_line_name_in_distinct_instances_is_not_a_conflict(self):
        model = dict(MODEL, agentRefs=["a", "b"],
                     stateRefs=[dict(id="W", permission="write"), dict(id="R", permission="read")])
        rows = [ROW, dict(ROW, agentRef="b", stateRef="R"),
                dict(ROW, instancePath="top.b", agentRef="b"), dict(ROW, instancePath="top.b", stateRef="R")]
        result = analyze_scoped(model, rows)
        self.assertEqual([i["lineCoherence"]["invariants"][0]["status"] for i in result["instances"]],
                         ["pass", "pass"])
        conflict = analyze_scoped(model, [ROW, dict(ROW, agentRef="b")])
        self.assertEqual(conflict["instances"][0]["lineCoherence"]["invariants"][0]["status"], "violation")

    def test_stale_and_unscoped_records_are_not_compared(self):
        result = analyze_scoped(MODEL, [dict(ROW, snapshotId="old"), dict(ROW, instancePath=None)],
                                [dict(ROW, profileId="other", kind="write")])
        self.assertEqual(result["instances"], [])
        self.assertEqual([r["status"] for r in result["unknownRecords"]], ["unknown"] * 3)
        self.assertFalse(result["behaviorVerified"])

    def test_litmus_scope_and_line_judgements_are_independent(self):
        litmus = dict(snapshotId="s", profileId="p", instancePath="top.a",
                      allowedOutcomes=["ok"], forbiddenOutcomes=["bad"])
        result = analyze_scoped(MODEL, [ROW, dict(ROW, agentRef="b")], litmus=litmus, outcomes=["ok"])
        self.assertEqual(result["instances"][0]["lineCoherence"]["invariants"][0]["status"], "violation")
        self.assertEqual(result["memoryOrdering"]["status"], "pass")
        stale = analyze_scoped(MODEL, litmus=dict(litmus, profileId="old"), outcomes=["ok"])
        self.assertEqual(stale["memoryOrdering"]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
