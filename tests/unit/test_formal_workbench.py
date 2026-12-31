import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_workbench as wb
from formal_solver import solve


class FormalWorkbenchTests(unittest.TestCase):
    def test_bmc_applies_assumptions_to_initial_frame(self):
        a = dict(op="var", name="a")
        not_a = dict(op="not", args=[a])
        result = solve(dict(kind="bmc", types=dict(a={"kind": "bool"}), assumptions=[not_a],
                            state=["a"], bound=0, initial=dict(op="lit", type={"kind": "bool"}, value=True),
                            transition=dict(op="lit", type={"kind": "bool"}, value=True), bad=a))
        self.assertEqual(result["result"], "UNSAT")

    def test_review_run_and_scope_isolation(self):
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1, documents=[])
        evidence = {"e": dict(occurrenceId="occ")}
        spec = dict(types={"a": {"kind": "bool"}}, evidence=[{}], assumptions=[], approximation="EXACT",
                    obligations=[dict(id="f", kind="SAT", origin="EXPLICIT", evidenceRefs=["e"],
                                      terms=dict(condition=dict(op="var", name="a")))])
        with tempfile.TemporaryDirectory() as tmp, patch.object(wb, "bound_evidence", return_value=evidence):
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            call = lambda op, actor, payload, s=scope: wb.action(tmp, s, op, actor, "review", payload)
            preview = call("formal-preview", "author", spec)
            saved = call("formal-save", "author", dict(spec=spec, previewDigest=preview["previewDigest"]))
            dg = saved["modelDigest"]
            with self.assertRaises(ValueError):
                call("formal-approve-preview", "author", dict(modelDigest=dg))
            approval = call("formal-approve-preview", "reviewer", dict(modelDigest=dg))
            call("formal-approve", "reviewer", dict(modelDigest=dg, previewDigest=approval["previewDigest"]))
            result = call("formal-run", "reviewer", dict(modelDigest=dg))
            self.assertEqual(result["items"][0]["result"], "SAT")
            self.assertEqual(call("formal-detail", "reviewer", dict(modelDigest=dg, index=0))["result"]["replay"], "CONFIRMED")
            payload = dict(modelDigest=dg, index=0, decision="APPROVE")
            with self.assertRaises(ValueError):
                call("formal-result-review-preview", "author", payload)
            review = call("formal-result-review-preview", "reviewer", payload)
            commit = dict(payload, previewDigest=review["previewDigest"])
            recorded = call("formal-result-review", "reviewer", commit)
            self.assertEqual((recorded["decision"], recorded["revision"]), ("APPROVE", 1))
            with self.assertRaises(ValueError):
                call("formal-result-review", "reviewer", commit)
            hold = dict(payload, decision="HOLD")
            preview = call("formal-result-review-preview", "reviewer", hold)
            self.assertEqual(preview["previous"]["revision"], 1)
            corrected = call("formal-result-review", "reviewer", dict(hold, previewDigest=preview["previewDigest"]))
            self.assertEqual(corrected["revision"], 2)
            import sqlite3
            from contextlib import closing
            from sael.verification.formal_result_review import coverage
            with closing(sqlite3.connect(Path(tmp, ".sael", "coverage", "formal.sqlite3"))) as db:
                counts = coverage(db, wb.scope_binding(scope), dg, 1)
                self.assertEqual((counts["reviewed"], counts["approved"], counts["approvedRate"]), (1, 0, 0))
            with self.assertRaises(ValueError):
                call("formal-page", "reviewer", dict(modelDigest=dg), dict(scope, snapshotId="s2"))

    def test_unsat_core_and_sensitivity(self):
        a = dict(op="var", name="a")
        r = solve(dict(kind="diagnose", types=dict(a={"kind": "bool"}),
                       assumptions=[a], query=dict(op="not", args=[a])))
        self.assertEqual(r["result"], "UNSAT")
        self.assertEqual(r["coreIndices"], [0])
        self.assertEqual(r["sensitivity"], ["SAT"])


if __name__ == "__main__":
    unittest.main()
