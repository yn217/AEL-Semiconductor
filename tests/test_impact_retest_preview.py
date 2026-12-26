import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from change_impact import ImpactRows, retest_preview


class RetestPreviewTest(unittest.TestCase):
    def test_report_reuses_retest_preview(self):
        rows = ImpactRows([])
        with patch("change_impact.retest_preview", return_value=["candidate"]) as build:
            self.assertIs(rows.retest(None), rows.retest(None))
            build.assert_called_once_with(rows, None)

    def test_union_scope_and_unresolved(self):
        model = SimpleNamespace(profile="D16", records={
            "O1": dict(kind="VerificationObligation", requirementId="R1"),
            "O2": dict(kind="VerificationObligation", requirementId="R2"),
            "P": dict(kind="VerificationPattern", expected=[
                dict(id="C1", obligationRefs=["O1"]),
                dict(id="C2", obligationRefs=["O2"]), dict(id="C3")]),
        })
        rows = [dict(id="R1", kind="Requirement", change="review_candidate", root="R1"),
                dict(id="O1", kind="VerificationObligation", change="review_candidate", root="R1"),
                dict(id="P", kind="VerificationPattern", change="review_candidate", root="R1"),
                dict(id="OLD", kind="VerificationPattern", change="removed", root="OLD")]
        result = retest_preview(rows, model)
        self.assertEqual(result[0], dict(obligationId="O1", profileId="D16", requirementId="R1", patternIds=["P"],
                                         reasons=["R1"], checkpoints=["P:C1"],
                                         targets=[dict(patternId="P", checkpointId="C1")], targetCount=1))
        self.assertNotIn("O2", str(result))
        self.assertIn(dict(unresolvedId="OLD", reason="removed", profileId="D16"), result)
        self.assertIn(dict(unresolvedId="P", reason="unmapped:C3", profileId="D16"), result)
