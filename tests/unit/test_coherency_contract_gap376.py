"""#376 remaining gaps: non-adopted/unknown flags, unknown lineRef, unknown declarations, barrier in view."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import coherency_contract as coh
import coherency_view as view

S = dict(snapshotId="s1", profileId="p1")
MODEL = dict(S, protocolRef="PROTO-X", lineBytes=64, orderingModelRef="ORD-1", agentRefs=["a0", "a1"],
             stateRefs=[dict(id="M", permission="write"), dict(id="S", permission="read")],
             invariants=[dict(id="INV-1", kind="single_writer", adopted=True)],
             transitions=[], transientStates=[], snoopResponses=["ack"])
ROW = dict(S, lineRef="L0", agentRef="a0", stateRef="M", owner="a0", sharers=[], dirty=True, transientRefs=[])
ROW_A1 = dict(ROW, agentRef="a1", stateRef="S", dirty=False)


def statuses(results):
    return [r["status"] for r in results]


class AdoptedFlag(unittest.TestCase):
    def test_adopted_unknown_string_is_not_judged(self):
        model = dict(MODEL, invariants=[dict(id="INV-1", kind="single_writer", adopted="unknown")])
        res = coh.check_invariants(model, [ROW, ROW_A1])
        self.assertEqual(statuses(res), [coh.UNKNOWN])

    def test_adopted_false_is_not_judged(self):
        model = dict(MODEL, invariants=[dict(id="INV-1", kind="single_writer", adopted=False)])
        self.assertEqual(statuses(coh.check_invariants(model, [ROW])), [coh.UNKNOWN])

    def test_adopted_true_still_judged(self):
        self.assertEqual(statuses(coh.check_invariants(MODEL, [ROW, ROW_A1])), [coh.PASS])


class UnknownStrings(unittest.TestCase):
    def test_unknown_protocol_and_ordering_refs_are_findings(self):
        codes = {f["code"] for f in coh.check_model(dict(MODEL, protocolRef="unknown", orderingModelRef="unknown"))}
        self.assertIn("PROTOCOL_UNKNOWN", codes)
        self.assertIn("ORDERING_MODEL_UNKNOWN", codes)

    def test_unknown_permission_is_finding(self):
        model = dict(MODEL, stateRefs=[dict(id="M", permission="unknown")])
        codes = {f["code"] for f in coh.check_model(model)}
        self.assertIn("PERMISSION_UNKNOWN", codes)


class LineRefMissing(unittest.TestCase):
    def test_line_state_without_line_ref_is_unknown(self):
        row = dict(ROW, lineRef=None)
        self.assertEqual(statuses(coh.check_invariants(MODEL, [row])), [coh.UNKNOWN])

    def test_line_state_with_unknown_line_ref_is_unknown(self):
        row = dict(ROW, lineRef="unknown")
        self.assertEqual(statuses(coh.check_invariants(MODEL, [row, dict(row, agentRef="a1")])), [coh.UNKNOWN])

    def test_two_writes_on_unknown_line_are_not_a_conflict(self):
        ops = [dict(kind="write", lineRef="unknown", requesterRef="a0"),
               dict(kind="write", lineRef="unknown", requesterRef="a1")]
        result = coh.same_line_conflicts(ops)
        self.assertEqual(result["conflicts"], [])
        self.assertIn(1, result["unknownLine"])


class BarrierInView(unittest.TestCase):
    def test_incomplete_barrier_turns_pass_into_unknown(self):
        litmus = dict(id="LIT-1", snapshotId="s1", profileId="p1", allowedOutcomes=[{"r1": 1}],
                      forbiddenOutcomes=[], barriers=[dict(id="B1", kind="unknown", targets=[],
                                                          observationOrder="unknown")])
        obs = [dict(id="O1", litmusRef="LIT-1", outcome={"r1": 1}, snapshotId="s1", profileId="p1")]
        rows = view.litmus_results(litmus, obs, "s1", "p1")
        self.assertEqual([r["status"] for r in rows], ["unknown"])

    def test_complete_barrier_keeps_pass(self):
        litmus = dict(id="LIT-1", snapshotId="s1", profileId="p1", allowedOutcomes=[{"r1": 1}],
                      forbiddenOutcomes=[], barriers=[dict(id="B1", kind="full", targets=["L0"],
                                                          observationOrder="global")])
        obs = [dict(id="O1", litmusRef="LIT-1", outcome={"r1": 1}, snapshotId="s1", profileId="p1")]
        rows = view.litmus_results(litmus, obs, "s1", "p1")
        self.assertEqual([r["status"] for r in rows], ["pass"])


if __name__ == "__main__":
    unittest.main()
