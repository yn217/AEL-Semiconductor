import copy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_gate import REQUIRED_GATES, evaluate


class ReleaseGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "result.txt").write_text("recorded result", encoding="utf8")
        identity = dict(baselineCommit="commit", snapshotId="snap", profileId="fifo",
                        fixtureDigest="fixture")
        self.scope = dict(identity, requiredGateIds=sorted(REQUIRED_GATES))
        self.gates, self.evidence = [], []
        for gate in sorted(REQUIRED_GATES):
            self.gates.append(dict(id=gate, status="pass", evidenceRefs=[gate]))
            self.evidence.append(dict(identity, id=gate, gateId=gate, provenance="execution",
                result="pass", command="recorded command", environment="recorded environment",
                artifact="result.txt", sha256=hashlib.sha256(b"recorded result").hexdigest(),
                reviewerType="human", reviewRef="review-1"))

    def run_gate(self):
        return evaluate(self.scope, self.gates, self.evidence, self.root)

    def test_ready_requires_all_current_evidence_and_never_approves(self):
        self.assertEqual(self.run_gate(), {"decision": "ready_for_review", "blockers": []})
        for field, value, code in (("snapshotId", "old", "EVIDENCE_IDENTITY_MISMATCH"),
                                   ("profileId", "other", "EVIDENCE_IDENTITY_MISMATCH"),
                                   ("provenance", "DEMO", "EVIDENCE_NOT_PASS"),
                                   ("result", "not_run", "EVIDENCE_NOT_PASS")):
            with self.subTest(field=field):
                original = self.evidence[0][field]
                self.evidence[0][field] = value
                self.assertIn(code, {b["code"] for b in self.run_gate()["blockers"]})
                self.evidence[0][field] = original

    def test_missing_gates_human_review_and_changed_artifact_block(self):
        self.scope["requiredGateIds"].remove("performance")
        review = next(e for e in self.evidence if e["gateId"] == "independent_review")
        review["reviewerType"] = "model"
        (self.root / "result.txt").write_text("changed", encoding="utf8")
        codes = {b["code"] for b in self.run_gate()["blockers"]}
        self.assertTrue({"REQUIRED_GATE_OMITTED", "HUMAN_REVIEW_MISSING",
                         "ARTIFACT_DIGEST_MISMATCH"} <= codes)

    def test_na_requires_current_human_approval_and_file(self):
        self.scope["requiredGateIds"].append("optional")
        self.gates.append(dict(id="optional", status="NA", reason="outside scope", approvalRef="waiver"))
        self.assertIn("NA_UNAPPROVED", {b["code"] for b in self.run_gate()["blockers"]})
        approval = copy.deepcopy(self.evidence[0])
        approval.update(id="waiver", gateId="optional", provenance="human_approval", result="approved")
        self.evidence.append(approval)
        self.assertEqual(self.run_gate()["decision"], "ready_for_review")
        approval["artifact"] = "../outside.txt"
        self.assertEqual(self.run_gate()["decision"], "not_ready")

    def test_unrun_and_missing_evidence_block(self):
        self.gates[0]["status"] = "not_run"
        self.gates[1]["evidenceRefs"] = []
        codes = {b["code"] for b in self.run_gate()["blockers"]}
        self.assertTrue({"GATE_NOT_RUN", "EVIDENCE_MISSING"} <= codes)
