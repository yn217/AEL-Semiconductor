import tempfile
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_workbench as wb
import formal_workbench_gateway as gateway


class FormalGatewayTests(unittest.TestCase):
    def test_locate_is_bound_to_selected_formal_model(self):
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1)
        with patch("readonly_scope_cache.current_scope", return_value=([], scope)), \
                patch.object(gateway, "_ledger", side_effect=lambda _: sqlite3.connect(":memory:")), \
                patch.object(gateway, "_model", return_value=({"obligations": [{"id": "A"}, {"id": "B"}]},
                                                               {"modelDigest": "digest"})):
            def locate(oid):
                return gateway.dispatch("root", "s1", "p", "locate",
                                        dict(scopeId="scope", modelDigest="digest", obligationId=oid))
            self.assertEqual(locate("B"), dict(model={"modelDigest": "digest"}, index=1))
            with self.assertRaises(ValueError):
                locate("OTHER")

    def test_review_inspection_and_scope_isolation(self):
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1, documents=[])
        spec = dict(types={"a": {"kind": "bool"}}, evidence=[{}],
                    assumptions=[dict(id="A1", origin="ENVIRONMENT", evidenceRefs=["e"], expression=dict(op="var", name="a"))],
                    approximation="OVER", timeoutMs=1234,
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
            initial = call("obligations", modelDigest=dg)
            self.assertEqual(initial["items"][0]["result"], "NOT_RUN")
            self.assertEqual(initial["model"]["progress"], dict(decided=0, remaining=1, statuses={}))
            detail = call("inspect", modelDigest=dg, index=0)
            self.assertIsNone(detail["result"])
            with self.assertRaises(ValueError):
                call("evidence-bundle", modelDigest=dg, index=0)
            self.assertEqual(detail["assumptions"][0]["evidenceRefs"], ["e"])
            self.assertEqual(detail["evidence"]["e"]["occurrenceId"], "occ")
            self.assertEqual((detail["approximation"], detail["timeoutMs"]), ("OVER", 1234))
            with self.assertRaises(ValueError):
                call("formal-run", modelDigest=dg)
            with self.assertRaises(ValueError):
                call("formal-approve-preview", modelDigest=dg)
            approval = call("formal-approve-preview", "reviewer", modelDigest=dg)["previewDigest"]
            call("formal-approve", "reviewer", modelDigest=dg, previewDigest=approval)
            plan = call("run-preview", modelDigest=dg)
            self.assertEqual(plan["obligation"]["id"], "f")
            self.assertEqual(plan["index"], 0)
            with self.assertRaises(ValueError):
                call("formal-run", "reviewer", modelDigest=dg, previewDigest="stale")
            self.assertIsNone(call("inspect", modelDigest=dg, index=0)["result"])
            call("formal-run", "reviewer", modelDigest=dg, previewDigest=plan["previewDigest"])
            with self.assertRaises(ValueError):
                call("formal-run", "reviewer", modelDigest=dg, previewDigest=plan["previewDigest"])
            result = call("inspect", modelDigest=dg, index=0)["result"]
            self.assertEqual(result["result"], "SAT")
            self.assertIn("smtlib", result)
            package = call("evidence-bundle", modelDigest=dg, index=0)
            self.assertEqual(package["bundle"]["snapshotId"], "s1")
            self.assertEqual(package["bundle"]["result"], result)
            self.assertEqual(package["bundle"]["resultApproval"], "NOT_REVIEWED")
            self.assertEqual(package["bundleDigest"], wb.digest(package["bundle"]))
            progress = call("obligations", modelDigest=dg)["model"]["progress"]
            self.assertEqual(progress, dict(decided=1, remaining=0, statuses={"SAT": 1}))
            coverage = call("obligations", modelDigest=dg)["model"]["coverage"]
            self.assertEqual((coverage["expected"], coverage["recorded"], coverage["decided"]), (1, 1, 1))
            self.assertTrue(coverage["modelApproved"])
            self.assertIsNone(coverage["approvedRate"])
            plan = call("sensitivity-preview", modelDigest=dg, index=0, assumptionId="A1")
            self.assertEqual(plan["assumption"]["id"], "A1")
            with self.assertRaises(ValueError):
                call("formal-sensitivity", "reviewer", modelDigest=dg, index=0, assumptionId="A1", previewDigest="stale")
            args = dict(modelDigest=dg, index=0, assumptionId="A1", previewDigest=plan["previewDigest"])
            comparison = call("formal-sensitivity", "reviewer", **args)
            self.assertEqual(comparison["without"]["modelReview"], "WHAT_IF_UNAPPROVED")
            self.assertFalse(comparison["reused"])
            self.assertTrue(call("formal-sensitivity", "reviewer", **args)["reused"])
            self.assertEqual(call("inspect", modelDigest=dg, index=0)["result"], result)
            with patch("readonly_scope_cache.current_scope", return_value=([], dict(scope, snapshotId="s2"))):
                with self.assertRaises(ValueError):
                    call("inspect", modelDigest=dg, index=0)


if __name__ == "__main__":
    unittest.main()
