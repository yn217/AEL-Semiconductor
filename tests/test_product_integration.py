import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from product_integration import compute_decision, recompute, record_human_decision, current, gate_digest
from release_gate import scope_digest

SCOPE = dict(baselineCommit="c", snapshotId="s", profileId="p", fixtureDigest="f", stage="M2")
READY = {"decision": "ready_for_review", "blockers": []}
NOT = {"decision": "not_ready", "blockers": [{"code": "GATE_FAIL", "target": "must"}]}
T = "2026-12-22T00:00:00Z"


def human(result="approved", scope=SCOPE, gate=READY, rid="alice"):
    return dict(provenance="human_approval", reviewerType="human", result=result, reviewerId=rid,
                scopeDigest=scope_digest(scope), gateDigest=gate_digest(gate))


class ProductIntegrationTest(unittest.TestCase):
    def test_core_never_approves(self):
        d = compute_decision(SCOPE, READY, T)
        self.assertEqual(d["decision"], "ready_for_review")
        self.assertEqual(set(d), {"scopeDigest", "gateDigest", "decision", "reviewerRefs", "unresolvedRefs", "riskRefs", "decidedAt"})
        n = compute_decision(SCOPE, NOT, T)
        self.assertEqual((n["decision"], n["unresolvedRefs"]), ("not_ready", ["GATE_FAIL:must"]))

    def test_unrecognized_or_inconsistent_gate_result_rejected(self):
        for bad in ({}, {"decision": "approved", "blockers": []},
                    {"decision": "ready_for_review", "blockers": [{"code": "X"}]}, None):
            with self.assertRaises(ValueError):
                compute_decision(SCOPE, bad, T)
        with self.assertRaises(ValueError):
            compute_decision(SCOPE, READY, "yesterday")

    def test_human_approval_flow(self):
        h = record_human_decision([], SCOPE, READY, "approved", human(), T)
        self.assertEqual((current(h)["decision"], current(h)["reviewerRefs"], len(h)), ("approved", ["alice"], 2))
        with self.assertRaises(ValueError):
            record_human_decision(h, SCOPE, READY, "approved", human(), T)

    def test_cannot_approve_not_ready_or_without_human(self):
        with self.assertRaises(ValueError):
            record_human_decision([], SCOPE, NOT, "approved", human(gate=NOT), T)
        for rec in (dict(human(), reviewerType="ai"), dict(human(), reviewerId=" "),
                    dict(human(), provenance="execution"), None):
            with self.assertRaises(ValueError):
                record_human_decision([], SCOPE, READY, "approved", rec, T)

    def test_stale_binding_rejected(self):
        with self.assertRaises(ValueError):
            record_human_decision([], SCOPE, READY, "approved", human(scope=dict(SCOPE, snapshotId="old")), T)
        with self.assertRaises(ValueError):
            record_human_decision([], SCOPE, READY, "approved", human(gate=NOT), T)

    def test_rejection_requires_human_record(self):
        h = record_human_decision([], SCOPE, NOT, "rejected", human("rejected", gate=NOT), T)
        self.assertEqual(current(h)["decision"], "rejected")
        with self.assertRaises(ValueError):
            record_human_decision([], SCOPE, NOT, "rejected", None, T)

    def test_version_change_recomputes_and_keeps_history(self):
        h = record_human_decision([], SCOPE, READY, "approved", human(), T)
        new_scope = dict(SCOPE, snapshotId="s2")
        h2 = recompute(h, new_scope, READY, "2026-12-23T00:00:00Z")
        self.assertEqual(h2[:len(h)], h)
        self.assertEqual(current(h2)["decision"], "ready_for_review")
        self.assertEqual(h2[len(h) - 1]["decision"], "approved")
        h3 = recompute(h2, new_scope, NOT, "2026-12-24T00:00:00Z")
        self.assertEqual(current(h3)["decision"], "not_ready")
        self.assertEqual(len(recompute(h3, new_scope, NOT, "2026-12-25T00:00:00Z")), len(h3))

    def test_unchanged_final_decision_not_overwritten(self):
        h = record_human_decision([], SCOPE, READY, "approved", human(), T)
        self.assertEqual(recompute(h, SCOPE, READY, "2026-12-23T00:00:00Z"), h)


if __name__ == "__main__":
    unittest.main()
