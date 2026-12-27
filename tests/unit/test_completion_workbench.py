import hashlib
import tempfile
import unittest
from pathlib import Path

import completion_workbench as completion
import coverage_workbench as coverage


class CompletionWorkbenchTests(unittest.TestCase):
    def test_import_approval_and_source_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".sael" / "coverage").mkdir(parents=True)
            source = root / "spec.md"
            source.write_text("specification", encoding="utf8")
            scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1,
                storeVersion=1, denominatorState="FIXED", inventoryDigest="inventory", decompositionDigest="decomposition",
                documents=[dict(sourceId="d", revisionId="r", registration="REGISTERED",
                    relativePath="spec.md", sha256=hashlib.sha256(source.read_bytes()).hexdigest())],
                units=[dict(unitRef="d:1", sourceId="d", decomposition="COMPLETE")],
                entries=[dict(entryId="e", sourceId="d", unitRef="d:1", processingRole="PRIMARY",
                    processingState="COMPLETE", inputDigest="x", resultInputDigest="x")])
            metrics = {}
            for gate, family in (("GATE-003", "COV-002"), ("GATE-004", "COV-002")):
                sid = coverage.action(root, scope, "coverage-start", "author", "test",
                    dict(family=family, axis="PROCESSED"))["snapshotId"]
                coverage.action(root, scope, "coverage-advance", "author", "test", dict(snapshotId=sid))
                metrics[gate] = [sid]

            def call(op, actor="author", **payload):
                return completion.action(root, scope, op, actor, "test", payload)

            policy = dict(stage="L0_IMPORT", revision="1", metrics=metrics)
            preview = call("completion-policy-preview", **policy)
            pid = call("completion-policy-save", policy=policy, previewDigest=preview["previewDigest"])["policyId"]
            with self.assertRaises(ValueError):
                call("completion-policy-review-preview", policyId=pid)
            review = call("completion-policy-review-preview", "reviewer", policyId=pid)
            call("completion-policy-review", "reviewer", policyId=pid, previewDigest=review["previewDigest"])
            evaluated = call("completion-evaluate", policyId=pid)
            self.assertEqual(evaluated["report"]["overall"], "READY_FOR_APPROVAL")
            eid = evaluated["evaluationId"]
            final = call("completion-approve-preview", "approver", evaluationId=eid)
            result = call("completion-approve", "approver", evaluationId=eid, previewDigest=final["previewDigest"])
            self.assertEqual(result["overall"], "COMPLETE_WITHIN_SCOPE")
            source.write_text("changed", encoding="utf8")
            self.assertEqual(call("completion-current", evaluationId=eid)["status"], "STALE")
            with self.assertRaises(ValueError):
                call("completion-approve-preview", "approver", evaluationId=eid)

    def test_hard_gate_cannot_be_waived(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = dict(coverageScopeId="scope")
            with self.assertRaises(ValueError):
                completion.policy_body(Path(tmp), scope, dict(stage="L0_IMPORT", revision="1",
                    exceptionGates=["GATE-001"]))


if __name__ == "__main__":
    unittest.main()
