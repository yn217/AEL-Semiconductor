import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import completion_gate as cg

SNAP = "sha256-snap"
HUMAN = {"kind": "human", "id": "reviewer"}


def good(items=("a", "b")):
    return {"snapshotDigest": SNAP, "denominatorState": "FIXED",
            "expected": list(items), "valid": list(items), "approved": list(items)}


def policy(stage="L1_EXTRACTION", **gates):
    return {"policyRevision": "POL-1", "targetStage": stage, "approvedBy": "yn217", "gates": gates}


def inputs(stage="L1_EXTRACTION"):
    return {g: good() for g in cg.stage_gates(stage) if g != "GATE-030"}


def run(pol=None, data=None, approval=None, **kw):
    pol = pol or policy()
    data = data if data is not None else inputs(pol["targetStage"])
    return cg.evaluate(pol, data, SNAP, approval=approval, now="2026-01-01", **kw)


def waiver(gate="GATE-007", **over):
    w = {"id": "W1", "gateId": gate, "reason": "r", "impact": "i", "risk": "k", "owner": "o",
         "expires": "2026-12-31", "approver": HUMAN, "policyRevision": "POL-1", "snapshotDigest": SNAP}
    w.update(over)
    return w


class CompletionGateTest(unittest.TestCase):
    def test_final_approval_requires_explicit_snapshot_binding(self):
        report = run(approval={'approver': HUMAN})
        self.assertEqual(report['overall'], 'READY_FOR_APPROVAL')
        stale = run(approval={'approver': HUMAN, 'snapshotDigest': 'old'})
        self.assertEqual(stale['gates']['GATE-030']['status'], 'STALE')

    def test_stage_composition(self):
        self.assertEqual(len(cg.GATE_IDS), 30)
        self.assertEqual(cg.stage_gates("L0_IMPORT"),
                         {"GATE-001", "GATE-002", "GATE-003", "GATE-004", "GATE-029", "GATE-030"})
        self.assertIn("GATE-024", cg.stage_gates("L2_SPEC_REVIEW"))
        self.assertNotIn("GATE-025", cg.stage_gates("L3_BEHAVIOR_ANALYSIS"))
        self.assertEqual(len(cg.stage_gates("L6_VERIFICATION_ACCEPTANCE")), 30)

    def test_all_pass_needs_human_final_approval(self):
        r = run()
        self.assertEqual(r["overall"], "READY_FOR_APPROVAL")
        r = run(approval={"approver": HUMAN, "snapshotDigest": SNAP})
        self.assertEqual(r["overall"], "COMPLETE_WITHIN_SCOPE")
        r = run(approval={"approver": {"kind": "ai", "id": "model"}})
        self.assertEqual(r["overall"], "READY_FOR_APPROVAL")

    def test_missing_obligation_is_computed_from_sets_not_claimed_counts(self):
        d = inputs()
        d["GATE-007"] = dict(good(), valid=["a", "a"], claimedValid=2)
        g = run(data=d)["gates"]["GATE-007"]
        self.assertEqual(g["status"], "FAIL")
        self.assertIn("DUPLICATE_UNRESOLVED", g["reasonCodes"])
        self.assertIn("MISSING_OBLIGATIONS", g["reasonCodes"])
        self.assertEqual(g["remainingItems"], ["b"])
        self.assertEqual(run(data=d)["overall"], "INCOMPLETE")

    def test_partial_unexpected_and_unapproved(self):
        d = inputs()
        d["GATE-007"] = dict(good(), partial=["a"])
        self.assertIn("PARTIAL_RESULTS", run(data=d)["gates"]["GATE-007"]["reasonCodes"])
        d["GATE-007"] = dict(good(), valid=["a", "b", "zzz"])
        self.assertIn("UNEXPECTED_ITEMS", run(data=d)["gates"]["GATE-007"]["reasonCodes"])
        d["GATE-011"] = dict(good(), approved=["a"])
        pol = policy(**{"GATE-011": {"requiresApproval": True}})
        g = run(pol, d)["gates"]["GATE-011"]
        self.assertEqual((g["status"], g["remainingItems"]), ("FAIL", ["b"]))

    def test_provisional_denominator_is_unknown(self):
        d = inputs()
        d["GATE-005"] = dict(good(), denominatorState="PROVISIONAL")
        r = run(data=d)
        self.assertEqual(r["gates"]["GATE-005"]["status"], "UNKNOWN")
        self.assertEqual(r["overall"], "INCOMPLETE")

    def test_empty_set_requires_evidence(self):
        d = inputs()
        d["GATE-011"] = good(())
        self.assertIn("EMPTY_SET_WITHOUT_EVIDENCE", run(data=d)["gates"]["GATE-011"]["reasonCodes"])
        d["GATE-011"]["emptySetEvidence"] = "LEDGER-9"
        self.assertEqual(run(data=d)["gates"]["GATE-011"]["status"], "PASS")

    def test_upstream_fail_blocks_downstream_pass(self):
        d = inputs()
        d["GATE-005"] = dict(good(), valid=["a"])
        r = run(data=d)
        self.assertEqual(r["gates"]["GATE-005"]["status"], "FAIL")
        self.assertEqual(r["gates"]["GATE-006"]["status"], "BLOCKED")
        self.assertIn("DEPENDENCY_NOT_SATISFIED:GATE-005", r["gates"]["GATE-006"]["reasonCodes"])

    def test_exemption_must_be_allowed_and_kept_in_denominator(self):
        d = inputs()
        d["GATE-011"] = dict(good(), valid=["a"], exempt=["b"], exemptBasis=["approved"])
        pol = policy(**{"GATE-011": {"allowedExemptions": ["b"]}})
        g = run(pol, d)["gates"]["GATE-011"]
        self.assertEqual((g["status"], g["expected"]), ("PASS", 2))
        self.assertEqual(run(data=d)["gates"]["GATE-011"]["status"], "FAIL")

    def test_not_applicable_needs_approved_basis(self):
        d = inputs()
        d["GATE-011"] = {"snapshotDigest": SNAP, "notApplicable": {"basis": "none"}}
        self.assertEqual(run(data=d)["gates"]["GATE-011"]["status"], "FAIL")
        d["GATE-011"]["notApplicable"]["approver"] = HUMAN
        r = run(data=d)
        self.assertEqual(r["gates"]["GATE-011"]["status"], "NOT_APPLICABLE")

    def test_waiver_gives_conditional_completion_not_pass(self):
        d = inputs()
        d["GATE-011"] = dict(good(), valid=["a"], waivers=[waiver("GATE-011")])
        pol = policy(**{"GATE-011": {"waivable": True}})
        r = run(pol, d, approval={"approver": HUMAN, "snapshotDigest": SNAP})
        self.assertEqual(r["gates"]["GATE-011"]["status"], "WAIVED")
        self.assertEqual(r["gates"]["GATE-030"]["status"], "CONDITIONAL")
        self.assertEqual(r["gates"]["GATE-030"]["dependencyWaiverRefs"], ["W1"])
        self.assertEqual(r["overall"], "COMPLETE_WITH_EXCEPTIONS")
        for bad in (waiver("GATE-011", expires="2025-01-01"),
                    waiver("GATE-011", policyRevision="POL-OLD"),
                    waiver("GATE-011", expires="not-a-date"),
                    waiver("GATE-011", approver={"kind": "ai", "id": "m"}),
                    waiver("GATE-011", snapshotDigest="old"), waiver("GATE-011", reason="")):
            d["GATE-011"]["waivers"] = [bad]
            self.assertEqual(run(pol, d)["gates"]["GATE-011"]["status"], "FAIL")
        d["GATE-011"]["waivers"] = [waiver("GATE-011")]
        self.assertEqual(run(data=d)["gates"]["GATE-011"]["status"], "FAIL")

    def test_hard_blockers_cannot_be_waived(self):
        d = inputs()
        d["GATE-002"] = dict(good(), sourceHashMismatch=True, waivers=[waiver("GATE-002")])
        pol = policy(**{"GATE-002": {"waivable": True}})
        r = run(pol, d)
        self.assertEqual(r["gates"]["GATE-002"]["status"], "FAIL")
        self.assertEqual(r["overall"], "BLOCKED")
        d["GATE-002"] = dict(good(), expectedSetDigest="sha256-bad", waivers=[waiver("GATE-002")])
        r = run(pol, d)
        self.assertIn("EXPECTED_SET_TAMPERED", r["gates"]["GATE-002"]["reasonCodes"])
        self.assertEqual(r["gates"]["GATE-002"]["status"], "FAIL")
        d["GATE-002"] = dict(good(), expectedSetDigest=cg.set_digest(["a", "b"]))
        self.assertEqual(run(pol, d)["gates"]["GATE-002"]["status"], "PASS")

    def test_dependency_cycle_rejected(self):
        pol = policy(**{"GATE-001": {"dependsOn": ["GATE-002"]}})
        self.assertIn("DEPENDENCY_CYCLE", cg.validate_policy(pol))
        r = run(pol)
        self.assertEqual(r["overall"], "BLOCKED")
        self.assertEqual(r["gates"], {})

    def test_policy_validation(self):
        self.assertIn("POLICY_NOT_APPROVED", cg.validate_policy(dict(policy(), approvedBy=None)))
        self.assertIn("TARGET_STAGE_UNKNOWN", cg.validate_policy(dict(policy(), targetStage="L9")))

    def test_stale_input_and_snapshot_change_during_evaluation(self):
        d = inputs()
        d["GATE-007"]["snapshotDigest"] = "old"
        self.assertEqual(run(data=d)["overall"], "STALE")
        r = run(approval={"approver": HUMAN, "snapshotDigest": SNAP}, current_snapshot="sha256-changed")
        self.assertEqual(r["overall"], "STALE")
        self.assertEqual(r["supersededBySnapshot"], "sha256-changed")

    def test_unknown_bounded_and_error_never_pass(self):
        for key, val, status in (("boundedOnly", True, "UNKNOWN"), ("unknownItems", ["q1"], "UNKNOWN"),
                                 ("error", True, "ERROR")):
            d = inputs()
            d["GATE-007"] = dict(good(), **{key: val})
            r = run(data=d, approval={"approver": HUMAN, "snapshotDigest": SNAP})
            self.assertEqual(r["gates"]["GATE-007"]["status"], status)
            self.assertEqual(r["overall"], "INCOMPLETE")

    def test_missing_input_is_in_progress_and_l1_complete_not_l6(self):
        d = inputs()
        del d["GATE-007"]
        self.assertEqual(run(data=d)["overall"], "IN_PROGRESS")
        r = run(approval={"approver": HUMAN, "snapshotDigest": SNAP})
        self.assertEqual(r["overall"], "COMPLETE_WITHIN_SCOPE")
        self.assertNotIn("GATE-028", r["gates"])
        full = policy("L6_VERIFICATION_ACCEPTANCE")
        self.assertEqual(run(full, inputs("L1_EXTRACTION"))["overall"], "IN_PROGRESS")

    def test_manifest_digest_and_atomic_save(self):
        r = run(approval={"approver": HUMAN, "snapshotDigest": SNAP})
        m = cg.build_manifest(r, artifacts={"source": "sha256-s"}, search_bounds={"bmc": 20})
        again = cg.build_manifest(r, artifacts={"source": "sha256-s"}, search_bounds={"bmc": 20})
        self.assertEqual(m["manifestDigest"], again["manifestDigest"])
        self.assertNotEqual(m["manifestDigest"],
                            cg.build_manifest(r, artifacts={"source": "other"})["manifestDigest"])
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, "manifest.json")
            cg.save_manifest(m, path)
            self.assertEqual(json.load(open(path, encoding="utf8"))["overall"], "COMPLETE_WITHIN_SCOPE")
            self.assertEqual(os.listdir(t), ["manifest.json"])


if __name__ == "__main__":
    unittest.main()
