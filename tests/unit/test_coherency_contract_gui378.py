"""#378 docs/52 9.4: analysis and expected outcomes carried by the coherency read view."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import coherency_view as cv

S = dict(snapshotId="s1", profileId="p")
MODEL = dict(protocolRef="P", lineBytes=64, orderingModelRef="O", agentRefs=["A0", "A1"], transientStates=[],
             snoopResponses=[], stateRefs=[dict(id="M", permission="write"), dict(id="S", permission="read")],
             invariants=[dict(id="I1", kind="single_writer", adopted=True)], transitions=[])


def ls(i, agent, state, **kw):
    return dict(kind="LineState", id=i, lineRef="L0", agentRef=agent, stateRef=state, owner="unknown",
                sharers=[], dirty=False, transientRefs=[], **{**S, **kw})


class ExpectedOutcomes(unittest.TestCase):
    def test_allowed_and_forbidden_outcomes_are_shown(self):
        lit = dict(kind="Litmus", id="LT", allowedOutcomes=[dict(r=1)], forbiddenOutcomes=[dict(r=0)], **S)
        v = cv.read_view("s1", "p", [lit])
        self.assertEqual(v["litmus"][0]["allowedOutcomes"], [dict(r=1)])
        self.assertEqual(v["litmus"][0]["forbiddenOutcomes"], [dict(r=0)])

    def test_unstated_expectations_are_unknown_not_empty(self):
        v = cv.read_view("s1", "p", [dict(kind="Litmus", id="LT", **S)])
        self.assertEqual((v["litmus"][0]["allowedOutcomes"], v["litmus"][0]["forbiddenOutcomes"]), ("unknown", "unknown"))


class Analysis(unittest.TestCase):
    def test_model_record_drives_view_and_stale_model_does_not(self):
        model = dict(MODEL, kind="CoherenceModel", **S)
        rows = [ls("a", "A0", "M"), ls("b", "A1", "S")]
        view = cv.read_view("s1", "p", [model, *rows])
        self.assertEqual(view["analysis"]["lineCoherence"]["invariants"][0]["status"], "pass")
        stale = cv.read_view("s1", "p", rows, model=dict(model, snapshotId="old"))
        self.assertEqual(stale["analysis"]["status"], "unknown")

    def test_two_writers_on_same_line_is_violation(self):
        v = cv.read_view("s1", "p", [ls("a", "A0", "M"), ls("b", "A1", "M")], model=MODEL)
        inv = v["analysis"]["lineCoherence"]["invariants"]
        self.assertEqual([(r["invariant"], r["status"]) for r in inv], [("I1", "violation")])
        self.assertEqual(inv[0]["agents"], ["A0", "A1"])

    def test_single_writer_passes_when_other_agent_only_reads(self):
        v = cv.read_view("s1", "p", [ls("a", "A0", "M"), ls("b", "A1", "S")], model=MODEL)
        self.assertEqual([r["status"] for r in v["analysis"]["lineCoherence"]["invariants"]], ["pass"])

    def test_missing_model_is_unknown_not_pass(self):
        v = cv.read_view("s1", "p", [ls("a", "A0", "M")])
        self.assertEqual(v["analysis"], dict(status="unknown", reason="model not stated"))

    def test_analysis_is_json_serializable(self):
        import json
        json.dumps(cv.read_view("s1", "p", [ls("a", "A0", "M"), ls("b", "A1", "M")], model=MODEL))


if __name__ == "__main__":
    unittest.main()
