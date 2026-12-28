import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch

import coverage_workbench as coverage
import retry_workbench as retry


class RetryWorkbenchTests(unittest.TestCase):
    def test_partial_fenced_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".sael" / "coverage").mkdir(parents=True)
            entries = [dict(entryId=f"e{i}", occurrenceId=f"e{i}", sourceId="d", unitRef="d:1",
                processingRole="PRIMARY", processingState="PENDING") for i in range(2)]
            scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1,
                storeVersion=1, denominatorState="FIXED", documents=[dict(sourceId="d", revisionId="r", sha256="h")],
                units=[dict(unitRef="d:1", sourceId="d", decomposition="COMPLETE")], entries=entries)
            sid = coverage.action(root, scope, "coverage-start", "a", "test",
                                  dict(family="COV-003", axis="PROCESSED"))["snapshotId"]
            coverage.action(root, scope, "coverage-advance", "a", "test", dict(snapshotId=sid))
            primary = [dict(occurrenceId=e["occurrenceId"], perspectiveId="P", perspectiveRevision=1) for e in entries]
            parent = dict(taskId="parent", inputDigest="input", primary=primary, supplementary=[], passId="pass")
            shard = dict(plan={}, occurrenceRefs={e["occurrenceId"]: dict(digest="source") for e in entries})
            def call(op, actor="author", **p):
                return retry.action(root, scope, shard, parent, op, actor, "test", p)
            policy = dict(revision="1")
            pv = call("retry-policy-preview", **policy)
            pid = call("retry-policy-save", policy=policy, previewDigest=pv["previewDigest"])["policyId"]
            rv = call("retry-policy-review-preview", "reviewer", policyId=pid)
            call("retry-policy-review", "reviewer", policyId=pid, previewDigest=rv["previewDigest"])
            report = dict(gates={"GATE-007": dict(status="FAIL", reasons=["MISSING_OBLIGATIONS"], evidenceRefs=[sid])})
            def manifest(root, shard, parent, body, jid, attempt, remaining):
                return dict(contractVersion="candidate-1", taskId="RQ-" + jid, attemptId=attempt,
                    scopeDigest="scope", inputDigest=jid, passId="pass", requireScopeEvidence=True,
                    expected={e["key"]: e["entry"] for e in body["entries"] if e["key"] in remaining},
                    occurrences={e["entry"]["occurrenceId"]: dict(locators={"loc": "source"}) for e in body["entries"]})
            def stream(m, e):
                identity = {k: m[k] for k in ("contractVersion", "taskId", "attemptId", "scopeDigest", "inputDigest", "passId")}
                record = dict(type="obligation", **identity, obligationId=e["key"],
                    **e["entry"], disposition="NO_REQUIREMENT", requirements=[], findings=[],
                    unprocessedRanges=[], reason="対象範囲に要求なし", scopeChecked=["loc"])
                return "\n".join(json.dumps(x) for x in [dict(type="header", **identity), record,
                    dict(type="trailer", returnedCount=1)]) + "\n"
            with patch.object(retry, "current_evaluation", return_value=report), patch.object(retry, "retry_manifest", side_effect=manifest):
                plan = dict(policyId=pid, evaluationId="eval", gateId="GATE-007", snapshotId=sid)
                pv = call("retry-plan-preview", **plan)
                jid = call("retry-plan-save", plan=plan, previewDigest=pv["previewDigest"])["jobId"]
                job = pv["job"]
                self.assertEqual(len(job["entries"]), 2)
                lease = call("retry-claim", "worker", jobId=jid)
                preview = call("retry-detail", jobId=jid)["recovery"]
                self.assertEqual((preview["state"], preview["expectedCount"], preview["remainingCount"]),
                                 ("RUNNING", 2, 2))
                self.assertTrue(preview["requiresRevalidation"])
                e = job["entries"][0]
                m = manifest(root, shard, parent, job, jid, lease["attempt"], {x["key"] for x in job["entries"]})
                args = dict(jobId=jid, inputDigest=jid, attempt=lease["attempt"], generation=lease["generation"],
                            raw=stream(m, e))
                with self.assertRaises(ValueError):
                    call("retry-submit", "other", **args)
                self.assertEqual(call("retry-submit", "worker", **args)["state"], "PARTIAL")
                preview = call("retry-detail", jobId=jid)["recovery"]
                self.assertEqual((preview["committedCount"], preview["remainingCount"]), (1, 1))
                call("retry-release", jobId=jid)
                second = call("retry-claim", "worker", jobId=jid)
                self.assertGreater(second["generation"], lease["generation"])
                with self.assertRaises(ValueError):
                    call("retry-submit", "worker", **args)
                e = job["entries"][1]
                m = manifest(root, shard, parent, job, jid, second["attempt"], {e["key"]})
                args.update(attempt=second["attempt"], generation=second["generation"], raw=stream(m, e))
                self.assertEqual(call("retry-submit", "worker", **args)["state"], "VALIDATED")


if __name__ == "__main__":
    unittest.main()
