"""#376 audit gaps: insufficient evidence must not become pass; mixed snapshot/profile; barrier observation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coherency_contract as coh

S = dict(snapshotId="s1", profileId="p1")
MODEL = dict(S, protocolRef="PROTO-X", lineBytes=64, orderingModelRef="ORD-1", agentRefs=["a0", "a1"],
             stateRefs=[dict(id="M", permission="write"), dict(id="S", permission="read")],
             invariants=[dict(id="INV-1", kind="single_writer", adopted=True),
                         dict(id="INV-2", kind="single_owner", adopted=True)],
             transitions=[], transientStates=[], snoopResponses=["ack"])
ROW = dict(S, lineRef="L0", agentRef="a0", stateRef="M", owner="a0", sharers=[], dirty=True, transientRefs=[])
ROW_A1 = dict(ROW, agentRef="a1", stateRef="S", owner="a0", dirty=False)
FULL_BARRIER = dict(id="B1", kind="full", targets=["L0"], observationOrder="global")


def statuses(results):
    return [r["status"] for r in results]


class CoreAcceptsSchemaShapes(unittest.TestCase):
    def test_schema_shaped_model_is_judged(self):
        self.assertEqual(coh.check_model(MODEL), [])
        self.assertEqual(statuses(coh.check_invariants(MODEL, [ROW, ROW_A1])), ["pass", "pass"])

    def test_agent_id_owner_conflict_is_violation(self):
        other = dict(ROW, agentRef="a1", stateRef="S", owner="a1")
        res = {r["invariant"]: r["status"] for r in coh.check_invariants(MODEL, [ROW, other])}
        self.assertEqual(res["INV-2"], "violation")


class NoPassWithoutEvidence(unittest.TestCase):
    def test_bad_permission_is_not_pass(self):
        m = dict(MODEL, stateRefs=[dict(id="M", permission="rw")])
        self.assertIn("BAD_PERMISSION", [f["code"] for f in coh.check_model(m)])
        self.assertEqual(statuses(coh.check_invariants(m, [ROW, ROW_A1])), ["unknown", "pass"])

    def test_unknown_permission_is_not_pass(self):
        m = dict(MODEL, stateRefs=[dict(id="M", permission="unknown")])
        self.assertEqual(statuses(coh.check_invariants(m, [ROW]))[0], "unknown")

    def test_missing_line_ref_is_unknown(self):
        row = {k: v for k, v in ROW.items() if k != "lineRef"}
        self.assertEqual(statuses(coh.check_invariants(MODEL, [row])), ["unknown", "unknown"])

    def test_unknown_owner_and_dirty_are_unknown(self):
        row = dict(ROW, owner="unknown", dirty="unknown")
        self.assertEqual(statuses(coh.check_invariants(MODEL, [row])), ["unknown", "unknown"])

    def test_missing_requester_on_double_write_is_unknown(self):
        ops = [dict(kind="write", lineRef="L0", requesterRef="a0"), dict(kind="write", lineRef="L0")]
        res = coh.same_line_conflicts(ops)
        self.assertEqual(res["conflicts"], [])
        self.assertEqual(res["unknownRequester"], [(0, 1)])

    def test_barrier_missing_observation_order_blocks_pass(self):
        lit = dict(allowedOutcomes=["a"], forbiddenOutcomes=[], barriers=[dict(id="B1", kind="full", targets=["L0"])])
        res = coh.analyze(MODEL, litmus=lit, outcomes=["a"])["memoryOrdering"]
        self.assertEqual(res["outcomes"][0]["status"], "unknown")
        self.assertEqual(res["status"], "unknown")

    def test_complete_barrier_allows_pass(self):
        lit = dict(allowedOutcomes=["a"], forbiddenOutcomes=["b"], barriers=[FULL_BARRIER])
        res = coh.analyze(MODEL, litmus=lit, outcomes=["a"])["memoryOrdering"]
        self.assertEqual(res["outcomes"][0]["status"], "pass")
        self.assertEqual(res["status"], "pass")

    def test_no_outcomes_is_not_pass(self):
        lit = dict(allowedOutcomes=["a"], forbiddenOutcomes=[], barriers=[FULL_BARRIER])
        self.assertEqual(coh.analyze(MODEL, litmus=lit)["memoryOrdering"]["status"], "unknown")


class SnapshotProfileScope(unittest.TestCase):
    def test_mixed_scope_rows_are_unknown_not_violation(self):
        other = dict(ROW, agentRef="a1", stateRef="M", owner="a1", snapshotId="s2", profileId="p2", lineRef="L1")
        res = coh.check_invariants(MODEL, [ROW, other])
        self.assertEqual(statuses(res), ["unknown", "unknown"])
        self.assertTrue(all("mixed" in r["reason"] for r in res))

    def test_rows_differing_from_model_scope_are_unknown(self):
        row = dict(ROW, snapshotId="s0")
        self.assertEqual(statuses(coh.check_invariants(MODEL, [row])), ["unknown", "unknown"])


if __name__ == "__main__":
    unittest.main()
