import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_workbench as wb
import formal_workbench_gateway as gateway


class FormalGatewayTests(unittest.TestCase):
    def test_review_inspection_and_scope_isolation(self):
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1, documents=[])
        spec = dict(types={"a": {"kind": "bool"}}, evidence=[{}], assumptions=[], approximation="EXACT",
                    obligations=[dict(id="f", kind="SAT", origin="EXPLICIT", evidenceRefs=["e"],
                                      terms=dict(condition=dict(op="var", name="a")))])
        with tempfile.TemporaryDirectory() as root, \
                patch("readonly_scope_cache.current_scope", return_value=([dict(scopeId="scope")], scope)), \
                patch.object(wb, "bound_evidence", return_value={"e": dict(occurrenceId="occ")}):
            Path(root, ".sael", "coverage").mkdir(parents=True)
            def call(op, actor="author", **payload):
                return gateway.dispatch(root, "s1", "p", op, dict(scopeId="scope", **payload), actor, "review")
            self.assertEqual(call("models")["items"], [])
            token = call("formal-preview", **spec)["previewDigest"]
            dg = call("formal-save", spec=spec, previewDigest=token)["modelDigest"]
            self.assertEqual(call("models")["items"][0]["modelDigest"], dg)
            self.assertEqual(call("obligations", modelDigest=dg)["items"][0]["result"], "NOT_RUN")
            self.assertIsNone(call("inspect", modelDigest=dg, index=0)["result"])
            with self.assertRaises(ValueError):
                call("formal-run", modelDigest=dg)
            with self.assertRaises(ValueError):
                call("formal-approve-preview", modelDigest=dg)
            approval = call("formal-approve-preview", "reviewer", modelDigest=dg)["previewDigest"]
            call("formal-approve", "reviewer", modelDigest=dg, previewDigest=approval)
            call("formal-run", "reviewer", modelDigest=dg)
            self.assertEqual(call("inspect", modelDigest=dg, index=0)["result"]["result"], "SAT")
            with patch("readonly_scope_cache.current_scope", return_value=([], dict(scope, snapshotId="s2"))):
                with self.assertRaises(ValueError):
                    call("inspect", modelDigest=dg, index=0)


if __name__ == "__main__":
    unittest.main()
