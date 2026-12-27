import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_workbench as wb
import formal_workbench_gateway as gateway


class FormalOperationPreviewTests(unittest.TestCase):
    def test_audit_and_retry_are_bound_to_model_and_previous_result(self):
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1, documents=[])
        spec = dict(types={"a": {"kind": "bool"}}, evidence=[{}], assumptions=[], approximation="EXACT",
                    obligations=[dict(id="o", kind="SAT", origin="EXPLICIT", evidenceRefs=["e"],
                                      terms=dict(condition=dict(op="var", name="a")))])
        with tempfile.TemporaryDirectory() as root, \
                patch("readonly_scope_cache.current_scope", return_value=([dict(scopeId="scope")], scope)), \
                patch.object(wb, "bound_evidence", return_value={"e": dict(occurrenceId="occ")}):
            Path(root, ".sael", "coverage").mkdir(parents=True)

            def call(op, actor="author", **payload):
                return gateway.dispatch(root, "s1", "p", op, dict(scopeId="scope", **payload), actor, "review")

            token = call("formal-preview", **spec)["previewDigest"]
            dg = call("formal-save", spec=spec, previewDigest=token)["modelDigest"]
            audit = call("assumption-audit-preview", modelDigest=dg)
            self.assertEqual(audit["modelDigest"], dg)
            with self.assertRaises(ValueError):
                call("formal-assumption-audit", modelDigest=dg)
            approval = call("formal-approve-preview", "reviewer", modelDigest=dg)["previewDigest"]
            call("formal-approve", "reviewer", modelDigest=dg, previewDigest=approval)
            plan = call("run-preview", modelDigest=dg)
            with patch.object(wb, "execute_static_batch", return_value=[dict(result="TIMEOUT")]):
                call("formal-run", "reviewer", modelDigest=dg, previewDigest=plan["previewDigest"])
                retry = call("retry-preview", modelDigest=dg, index=0)
                with self.assertRaises(ValueError):
                    call("formal-retry", "reviewer", modelDigest=dg, index=0, previewDigest="stale")
                call("formal-retry", "reviewer", modelDigest=dg, index=0, previewDigest=retry["previewDigest"])
            history = call("attempts", modelDigest=dg, index=0)
            self.assertEqual(history["items"], [dict(attempt=0, result=dict(result="TIMEOUT"))])
            with self.assertRaises(ValueError):
                call("formal-retry", "reviewer", modelDigest=dg, index=0, previewDigest=retry["previewDigest"])
            retry = call("retry-preview", modelDigest=dg, index=0)
            with patch.object(wb, "execute_static_batch", return_value=[dict(result="UNSAT")]):
                call("formal-retry", "reviewer", modelDigest=dg, index=0, previewDigest=retry["previewDigest"])
            with self.assertRaises(ValueError):
                call("retry-preview", modelDigest=dg, index=0)


if __name__ == "__main__":
    unittest.main()
