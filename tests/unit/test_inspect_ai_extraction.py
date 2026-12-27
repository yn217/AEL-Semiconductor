import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools import inspect_ai_extraction as inspection


class InspectionTest(unittest.TestCase):
    def test_bounded_audit(self):
        result = inspection.audit(12, 13)
        self.assertEqual([r["section"] for r in result["sections"]], ["SEC-012", "SEC-013"])
        self.assertTrue(all(m["exists"] for row in result["sections"] for m in row["modules"]))
        with self.assertRaises(ValueError):
            inspection.audit(8, 13)

    def test_missing_output_is_not_complete(self):
        manifest = dict(taskId="T", attemptId="A", expected=[
            dict(sourceOccurrenceId="S", perspectiveId="P", version="1", passId="A")])
        result = inspection.inspect_output(manifest, b"", {"finishReason": "stop"})
        self.assertFalse(result["complete"])
        self.assertEqual(len(result["missingKeys"]), 1)

    def test_blind_input_excludes_prior_and_detects_leak(self):
        bundle = dict(obligation=dict(reviewObligationId="R", mode="BLIND_REVIEW"),
                      source="原文", requirements=["SECRET"], prior=["SECRET"])
        package = inspection.review_input(bundle)["package"]
        self.assertNotIn("SECRET", json.dumps(package))
        with self.assertRaises(ValueError):
            inspection.review_input(dict(bundle, excludedTexts=["原文"]))

    def test_comparison_stays_pending(self):
        left = dict(id="A", guard="x && y", action={"accept": 1})
        right = dict(id="B", guard="y && x", action={"accept": 1})
        result = inspection.compare(dict(left=left, rights=[right]))
        self.assertFalse(result["semanticApproval"])
        self.assertEqual(result["pairs"][0]["reviewState"], "PENDING")


if __name__ == "__main__":
    unittest.main()
