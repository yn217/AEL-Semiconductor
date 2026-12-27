"""#376 scope and evidence gaps: snapshot/profile mixing, undeclared owners, missing lineRef, invalid permission."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import coherency_contract as coh

S = dict(snapshotId="s1", profileId="p1")
OTHER = dict(snapshotId="s2", profileId="p2")
MODEL = dict(S, protocolRef="PROTO-X", lineBytes=64, orderingModelRef="ORD-1", agentRefs=["a0", "a1"],
             stateRefs=[dict(id="M", permission="write"), dict(id="S", permission="read")],
             invariants=[dict(id="INV-1", kind="single_writer", adopted=True),
                         dict(id="INV-2", kind="single_owner", adopted=True)],
             transitions=[], transientStates=[], snoopResponses=["ack"])
ROW = dict(S, lineRef="L0", agentRef="a0", stateRef="M", owner="a0", sharers=[], dirty=True, transientRefs=[])
ROW_A1 = dict(ROW, agentRef="a1", stateRef="S", owner=None, dirty=False)
LITMUS = dict(S, id="LIT-1", allowedOutcomes=["r1=1"], forbiddenOutcomes=["r1=0"], barriers=[])
OP = dict(S, kind="write", lineRef="L0", phase="req", requesterRef="a0")


def statuses(results):
    return [r["status"] for r in results]


class ScopeMixing(unittest.TestCase):
    def test_mixed_line_scope_is_unknown_not_violation(self):
        rows = [ROW, dict(ROW_A1, snapshotId="s2", profileId="p2")]
        results = coh.check_invariants(MODEL, rows)
        self.assertEqual(statuses(results), ["unknown", "unknown"])

    def test_mixed_operation_scope_has_no_conflicts(self):
        ops = [OP, dict(OP, requesterRef="a1", **OTHER)]
        out = coh.analyze(MODEL, [ROW, ROW_A1], ops)["lineCoherence"]["conflicts"]
        self.assertEqual(out["conflicts"], [])
        self.assertEqual(out["unknownScope"], [0, 1])

    def test_same_scope_conflict_still_detected(self):
        ops = [OP, dict(OP, requesterRef="a1")]
        out = coh.analyze(MODEL, [ROW, ROW_A1], ops)["lineCoherence"]["conflicts"]
        self.assertEqual(out["conflicts"], [(0, 1)])
        self.assertEqual(out["unknownScope"], [])

    def test_litmus_of_other_profile_is_unknown(self):
        ordering = coh.analyze(MODEL, [], [], dict(LITMUS, **OTHER), ["r1=1"])["memoryOrdering"]
        self.assertEqual(ordering["status"], "unknown")

    def test_matching_litmus_pass(self):
        ordering = coh.analyze(MODEL, [], [], LITMUS, ["r1=1"])["memoryOrdering"]
        self.assertEqual(ordering["status"], "pass")


class EvidenceGaps(unittest.TestCase):
    def test_two_declared_owners_violation(self):
        results = coh.check_invariants(MODEL, [ROW, dict(ROW_A1, owner="a1")])
        self.assertIn("violation", statuses(results))

    def test_invalid_permission_is_unknown(self):
        model = dict(MODEL, stateRefs=[dict(id="M", permission="rw"), dict(id="S", permission="read")])
        results = coh.check_invariants(model, [ROW, ROW_A1])
        writer = [r for r in results if r["invariant"] == "INV-1"]
        self.assertEqual(statuses(writer), ["unknown"])

    def test_operation_without_line_ref_is_unknown(self):
        op = dict(OP, lineRef=None)
        findings = [f for f in coh.check_operation(MODEL, op) if f["code"] == "LINE_REF_MISSING"]
        self.assertEqual(statuses(findings), ["unknown"])


if __name__ == "__main__":
    unittest.main()
