"""docs/100 §8.2 evidence identity and artifact separation."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from product_integration import evaluate_gate, validate_evidence


class EvidenceContract(unittest.TestCase):
    def setUp(self):
        self.gate = dict(requirementId="R1", acceptanceId="A1", devTaskId="D1", stage="M2",
                         applicability="required", status="pass", evidenceRefs=["E1"], blockingReason=None)
        self.evidence = dict(testId="T1", commit="C1", fixtureDigest="F1", environment="local",
                             command="python test.py", expected="ok", actual="ok", result="pass", provenance="execution",
                             profileId="P1", snapshotId="S1", requirementId="R1", acceptanceId="A1",
                             artifactRefs=[dict(kind="execution_log", ref="run.log")])

    def evaluate(self, gate=None, evidence=None, **kw):
        return evaluate_gate(gate or self.gate, {"E1": evidence or self.evidence}, "C1", "F1",
                             profile_id="P1", snapshot_id="S1", **kw)["status"]

    def test_current_evidence_and_mismatched_identity(self):
        self.assertEqual(self.evaluate(), "pass")
        for field, value in (("commit", "C0"), ("fixtureDigest", "F0"), ("profileId", "P0"),
                             ("snapshotId", "S0"), ("requirementId", "R2"), ("acceptanceId", "A2")):
            with self.subTest(field=field):
                self.assertEqual(self.evaluate(evidence=dict(self.evidence, **{field: value})), "stale")
        missing = dict(self.evidence)
        del missing["profileId"]
        self.assertEqual(self.evaluate(evidence=missing), "stale")
        self.assertEqual(self.evaluate(gate=dict(self.gate, profileId="P0")), "unknown")

    def test_spec_and_duplicate_artifacts_cannot_be_execution(self):
        for kind in ("screenshot", "json_expectation", "test_spec"):
            record = dict(self.evidence, artifactRefs=[dict(kind=kind, ref="artifact")])
            self.assertTrue(validate_evidence(record))
            self.assertEqual(self.evaluate(evidence=record), "incomplete")
        duplicate = dict(self.evidence, artifactRefs=[dict(kind="test_spec", ref="same"),
                                                      dict(kind="execution_log", ref="same")])
        self.assertEqual(self.evaluate(evidence=duplicate), "incomplete")
        self.assertEqual(self.evaluate(gate=dict(self.gate, evidenceRefs=["E1", "E1"])), "unknown")

    def test_missing_context_and_required_na_cannot_pass(self):
        self.assertEqual(evaluate_gate(self.gate, {"E1": self.evidence}, None, "F1")["status"], "unknown")
        gate = dict(self.gate, status="NA", naApprovalRef="AP")
        approval = dict(provenance="human_approval", reviewerType="human", reviewerId="reviewer",
                        result="approved", rationale="reason", commit="C1", fixtureDigest="F1",
                        profileId="P1", snapshotId="S1",
                        **{k: gate[k] for k in ("requirementId", "acceptanceId", "devTaskId", "stage")})
        self.assertEqual(self.evaluate(gate=gate, approvals={"AP": approval}), "unknown")
        gate["applicability"] = "NA"
        self.assertEqual(self.evaluate(gate=gate, approvals={"AP": approval}), "NA")
        self.assertEqual(self.evaluate(gate=gate, approvals={"AP": dict(approval, profileId="P0")}), "unknown")


if __name__ == "__main__":
    unittest.main()
