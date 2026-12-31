import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from product_integration import evaluate_gate, validate_evidence
from product_integration import compute_decision, recompute, record_human_decision, current, gate_digest
from release_gate import scope_digest


def evidence(**over):
    base = dict(testId="t", commit="c1", fixtureDigest="f1", environment="env", command="cmd",
                expected="e", actual="e", result="pass", provenance="execution",
                artifactRefs=[{"kind": "execution_log", "ref": "log.txt"}])
    base.update(over)
    return base


def gate(**over):
    base = dict(requirementId="PRD-1", acceptanceId="AT-1", devTaskId="DEV-1", stage="M2",
                applicability="required", status="pass", evidenceRefs=["e1"], blockingReason=None)
    base.update(over)
    return base


def run(g, ev=None, approvals=None, commit="c1", fixture="f1"):
    return evaluate_gate(g, {"e1": ev if ev is not None else evidence()}, commit, fixture, approvals)


class ProductIntegrationTest(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(run(gate())["status"], "pass")

    def test_fail_result(self):
        self.assertEqual(run(gate(), evidence(result="fail"))["status"], "fail")

    def test_stale_commit_and_fixture(self):
        self.assertEqual(run(gate(), commit="c2")["status"], "stale")
        self.assertEqual(run(gate(), fixture="f2")["status"], "stale")

    def test_no_evidence_is_not_run(self):
        self.assertEqual(run(gate(evidenceRefs=[]))["status"], "not_run")

    def test_missing_evidence_incomplete(self):
        self.assertEqual(run(gate(evidenceRefs=["zzz"]))["status"], "incomplete")

    def test_test_spec_only_not_counted(self):
        ev = evidence(artifactRefs=[{"kind": "test_spec", "ref": "spec.md"}])
        self.assertTrue(validate_evidence(ev))
        self.assertEqual(run(gate(), ev)["status"], "incomplete")

    def test_screenshot_and_json_alone_not_execution(self):
        ev = evidence(artifactRefs=[{"kind": "screenshot", "ref": "a.png"},
                                    {"kind": "json_expectation", "ref": "x.json"}])
        self.assertEqual(run(gate(), ev)["status"], "incomplete")

    def test_invalid_evidence_fields(self):
        self.assertTrue(validate_evidence(evidence(artifactRefs=[{"kind": "video", "ref": "v"}])))
        self.assertTrue(validate_evidence(evidence(command="")))
        self.assertTrue(validate_evidence(evidence(result="maybe")))
        self.assertTrue(validate_evidence(evidence(reviewRef="")))
        self.assertTrue(validate_evidence("x"))
        self.assertEqual(validate_evidence(evidence(reviewRef="rev-1")), [])

    def test_declared_pass_without_support_is_not_pass(self):
        self.assertNotEqual(run(gate(), evidence(command=""))["status"], "pass")
        self.assertNotEqual(run(gate(), evidence(provenance=None))["status"], "pass")
        self.assertNotEqual(run(gate(), evidence(actual="different"))["status"], "pass")

    def test_declared_status_not_trusted(self):
        self.assertEqual(run(gate(status="fail"))["status"], "incomplete")

    def test_invalid_status_unknown(self):
        self.assertEqual(run(gate(status="passed"))["status"], "unknown")
        self.assertEqual(run(gate(requirementId=""))["status"], "unknown")
        self.assertEqual(evaluate_gate(None, {}, "c", "f")["status"], "unknown")

    def test_na_needs_approval_and_rationale(self):
        g = gate(status="NA", applicability="not_applicable", evidenceRefs=[], naApprovalRef="ap")
        self.assertEqual(run(g)["status"], "unknown")
        self.assertEqual(run(g, approvals={"ap": {"approver": "yn217"}})["status"], "unknown")
        approval = dict(provenance="human_approval", reviewerType="human", reviewerId="yn217",
                        result="approved", rationale="out of scope", commit="c1", fixtureDigest="f1",
                        **{k: g[k] for k in ("requirementId", "acceptanceId", "devTaskId", "stage")})
        self.assertEqual(run(g, approvals={"ap": approval})["status"], "NA")
        self.assertEqual(run(g, approvals={"ap": dict(approval, reviewerType="ai")})["status"], "unknown")
        self.assertEqual(run(g, approvals={"ap": dict(approval, commit="old")})["status"], "unknown")

    def test_applicability_undefined_or_invalid_unknown(self):
        g = gate()
        del g["applicability"]
        self.assertEqual(run(g)["status"], "unknown")
        for bad in (None, "", "optional", "REQUIRED", 1, ["required"]):
            with self.subTest(applicability=bad):
                self.assertEqual(run(gate(applicability=bad))["status"], "unknown")

    def test_malformed_evidence_refs_and_blocking_reason_unknown(self):
        for bad in ("e1", [1], {"e1": 1}):
            with self.subTest(evidenceRefs=bad):
                self.assertEqual(run(gate(evidenceRefs=bad))["status"], "unknown")
        self.assertEqual(run(gate(blockingReason=5))["status"], "unknown")
        self.assertEqual(run(gate(evidenceRefs=[], blockingReason="waiting"))["status"], "not_run")

    def test_not_applicable_with_pass_status_unknown(self):
        self.assertEqual(run(gate(applicability="NA"))["status"], "unknown")



SCOPE = dict(baselineCommit="c", snapshotId="s", profileId="p", fixtureDigest="f", stage="M2")
READY = {"decision": "ready_for_review", "blockers": [], "scopeDigest": scope_digest(SCOPE)}
NOT = {"decision": "not_ready", "blockers": [{"code": "GATE_FAIL", "target": "must"}], "scopeDigest": scope_digest(SCOPE)}
T = "2026-12-22T00:00:00Z"


def human(result="approved", scope=SCOPE, gate=READY, rid="alice"):
    return dict(provenance="human_approval", reviewerType="human", result=result, reviewerId=rid,
                scopeDigest=scope_digest(scope), gateDigest=gate_digest(gate))


class ReleaseDecisionTest(unittest.TestCase):
    def test_unbound_or_stale_gate_cannot_approve(self):
        other = dict(SCOPE, snapshotId="new")
        for gate in (READY, dict(READY, scopeDigest=None)):
            with self.subTest(gate=gate):
                decision = compute_decision(other, gate, T)
                self.assertEqual(decision["decision"], "not_ready")
                self.assertIn("GATE_SCOPE_MISMATCH:scope", decision["unresolvedRefs"])
                with self.assertRaises(ValueError):
                    record_human_decision([], other, gate, "approved", human(scope=other, gate=gate), T)
        fresh = dict(READY, scopeDigest=scope_digest(other))
        self.assertNotEqual(gate_digest(READY), gate_digest(fresh))
        self.assertEqual(compute_decision(other, fresh, T)["decision"], "ready_for_review")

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

    def test_unknown_gate_result_is_kept_and_cannot_be_approved(self):
        unknown = {"decision": "unknown", "blockers": [{"code": "FINDINGS_UNKNOWN", "target": "findings"}], "scopeDigest": scope_digest(SCOPE)}
        d = compute_decision(SCOPE, unknown, T)
        self.assertEqual((d["decision"], d["unresolvedRefs"]), ("unknown", ["FINDINGS_UNKNOWN:findings"]))
        with self.assertRaises(ValueError):
            record_human_decision([], SCOPE, unknown, "approved", human(gate=unknown), T)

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
        self.assertEqual(current(h2)["decision"], "not_ready")
        self.assertEqual(h2[len(h) - 1]["decision"], "approved")
        h3 = recompute(h2, new_scope, NOT, "2026-12-24T00:00:00Z")
        self.assertEqual(current(h3)["decision"], "not_ready")
        self.assertEqual(len(recompute(h3, new_scope, NOT, "2026-12-25T00:00:00Z")), len(h3))

    def test_risk_refs_abnormal_values_rejected(self):
        for bad in (["r1", "r1"], ["r1", ""], [""], ["r1", 2], "r1", None, {"r1": 1}):
            with self.subTest(riskRefs=bad):
                with self.assertRaises(ValueError):
                    compute_decision(SCOPE, READY, T, bad)
        d = compute_decision(SCOPE, READY, T, ["r2", "r1"])
        self.assertEqual(d["riskRefs"], ["r1", "r2"])
        self.assertEqual(compute_decision(SCOPE, READY, T)["riskRefs"], [])

    def test_profile_id_only_change_is_a_version_change(self):
        other = dict(SCOPE, profileId="p2")
        self.assertNotEqual(compute_decision(SCOPE, READY, T)["scopeDigest"], compute_decision(other, READY, T)["scopeDigest"])
        h = record_human_decision([], SCOPE, READY, "approved", human(), T)
        with self.assertRaises(ValueError):
            record_human_decision([], other, READY, "approved", human(), T)
        h2 = recompute(h, other, READY, "2026-12-23T00:00:00Z")
        self.assertEqual((len(h2), current(h2)["decision"]), (len(h) + 1, "not_ready"))
        self.assertEqual(h2[:len(h)], h)

    def test_decided_at_offset_and_validity_boundaries(self):
        for ok in ("2026-12-22T09:00:00+09:00", "2026-12-22T00:00:00.123Z", "2026-12-21T19:00:00-05:00"):
            with self.subTest(ok=ok):
                self.assertEqual(compute_decision(SCOPE, READY, ok)["decidedAt"], ok)
        for bad in ("2026-12-22T00:00:00", "2026-12-22", "2026-13-01T00:00:00Z", "2026-12-32T00:00:00Z",
                    "2026-12-22T24:00:00Z", "2026-12-22T00:60:00Z", "2026-12-22T00:00:00+24:00",
                    "2026-12-22T00:00:00+09:60", None, 5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    compute_decision(SCOPE, READY, bad)

    def test_unchanged_final_decision_not_overwritten(self):
        h = record_human_decision([], SCOPE, READY, "approved", human(), T)
        self.assertEqual(recompute(h, SCOPE, READY, "2026-12-23T00:00:00Z"), h)


if __name__ == "__main__":
    unittest.main()
