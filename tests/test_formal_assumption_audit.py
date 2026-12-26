import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import formal_workbench as wb


class AssumptionAuditTests(unittest.TestCase):
    def test_contradiction_core_is_recorded_before_approval(self):
        a = dict(op="var", name="a")
        scope = dict(coverageScopeId="scope", snapshotId="s1", profileId="p", generation=1, documents=[])
        spec = dict(types={"a": {"kind": "bool"}}, evidence=[{}], approximation="UNKNOWN",
                    assumptions=[dict(id="A", origin="EXPLICIT", evidenceRefs=["e"], expression=a),
                                 dict(id="B", origin="ASSUMPTION", evidenceRefs=["e"], expression=dict(op="not", args=[a]))],
                    obligations=[dict(id="F", kind="SAT", origin="EXPLICIT", evidenceRefs=["e"], terms=dict(condition=a))])
        with tempfile.TemporaryDirectory() as root, patch.object(wb, "bound_evidence", return_value={"e": {}}):
            Path(root, ".sael", "coverage").mkdir(parents=True)
            token = wb.action(root, scope, "formal-preview", "author", "review", spec)["previewDigest"]
            dg = wb.action(root, scope, "formal-save", "author", "review", dict(spec=spec, previewDigest=token))["modelDigest"]
            call = lambda: wb.action(root, scope, "formal-assumption-audit", "reviewer", "audit", dict(modelDigest=dg))
            result = call()
            self.assertEqual(result["result"], "UNSAT")
            self.assertEqual(set(result["core"]), {"A", "B"})
            self.assertFalse(result["coreIsMinimal"])
            self.assertTrue(call()["reused"])
            with self.assertRaises(ValueError):
                wb.action(root, scope, "formal-run", "reviewer", "run", dict(modelDigest=dg))


if __name__ == "__main__":
    unittest.main()
