"""Cross-context acceptance pairs for docs/100. All evidence is synthetic."""
import tests  # checkout bootstrap
import copy
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
from acceptance import test_product_integration_acceptance as fixtures
from product_integration import gate_digest, record_human_decision, recompute
from release_gate import scope_digest


class ContextAcceptance(fixtures.Fixture):
    def test_sys100_02_one_current_record_does_not_mask_another_stale_record(self):
        self.assertReady()
        gate = next(g for g in self.gates if g["id"] == "security")
        extra = dict(self.ev("security"), id="security-previous", snapshotId="previous")
        self.evidence.append(extra)
        gate["evidenceRefs"].append(extra["id"])
        self.assertBlocked("EVIDENCE_IDENTITY_MISMATCH")
        extra["snapshotId"] = self.scope["snapshotId"]
        extra["profileId"] = "other-profile"
        self.assertBlocked("EVIDENCE_IDENTITY_MISMATCH")
        extra["profileId"] = self.scope["profileId"]
        self.assertReady()

    def test_sys100_01_03_approval_cannot_survive_changed_evidence(self):
        original = self.run_gate()
        self.assertEqual(original["decision"], "ready_for_review")
        stamp = "2026-12-22T00:00:00Z"
        approval = dict(provenance="human_approval", reviewerType="human", reviewerId="reviewer",
                        result="approved", scopeDigest=scope_digest(self.scope), gateDigest=gate_digest(original))
        history = record_human_decision([], self.scope, original, "approved", approval, stamp)
        canon = self.root / "canonical.md"
        canon.write_bytes(b"original specification\n")
        before = hashlib.sha256(canon.read_bytes()).hexdigest()
        self.ev("must")["provenance"] = "DEMO"
        inputs = copy.deepcopy((self.scope, self.gates, self.evidence, self.requirement_gates))
        changed = self.run_gate()
        self.assertEqual(changed["decision"], "not_ready")
        self.assertIn("EVIDENCE_NOT_PASS", {b["code"] for b in changed["blockers"]})
        self.assertEqual(inputs, (self.scope, self.gates, self.evidence, self.requirement_gates))
        self.assertEqual(hashlib.sha256(canon.read_bytes()).hexdigest(), before)
        updated = recompute(history, self.scope, changed, stamp)
        self.assertEqual(updated[:len(history)], history)
        self.assertEqual(updated[-1]["decision"], "not_ready")
        with self.assertRaises(ValueError):
            record_human_decision(updated, self.scope, changed, "approved", approval, stamp)

    def test_rel_d04_d06_excluded_scope_and_required_evidence(self):
        self.assertReady()
        self.scope["excludedIds"] = ["POST-MVP"]
        self.rescope()
        self.assertReady()
        self.scope["devTaskIds"].append("POST-MVP")
        self.rescope()
        self.assertBlocked("SCOPE_EXCLUSIONS_INVALID")
        self.scope["devTaskIds"].remove("POST-MVP")
        self.rescope()
        self.assertReady()
        for name in ("performance", "security", "browser_e2e"):
            gate = next(g for g in self.gates if g["id"] == name)
            old = gate["evidenceRefs"]
            gate["evidenceRefs"] = []
            self.assertBlocked("EVIDENCE_MISSING")
            gate["evidenceRefs"] = old
        self.assertReady()


if __name__ == "__main__":
    unittest.main()
