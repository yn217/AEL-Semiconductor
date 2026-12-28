import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_spec_review as review


class IndependentReviewTest(unittest.TestCase):
    def setUp(self):
        self.plan = review.build_plan("S", "P", ["U1", "U2"], ["R1"])
        self.keys = review.issue_target_keys(self.plan, applicability={("U1", "SR-01"): "applicable"})
        self.key = next(k for k in self.keys if k["targetId"] == "U1" and k["ruleId"] == "SR-01")

    def run_for(self, role, affected):
        _, manifest = review.reviewer_input(role, self.key["keyId"], "SR-01", ["U1", "U2"], ["spec"])
        f = dict(targetKey=self.key["keyId"], ruleId="SR-01", classification="missing_candidate",
                 affectedRefs=[affected], sourceAnchorRefs=["A1"], searchScope=["U1", "U2"],
                 missingUnits=[], rationale="Check the full condition")
        return dict(manifest=manifest, findings=[f])

    def integrate(self, runs):
        return review.integrate_independent_reviews(self.plan, self.key, ["U1", "U2"], ["spec"], runs)

    def test_one_sided_findings_are_kept_without_completing_review(self):
        result = self.integrate({"A": self.run_for("A", "R1")})
        self.assertEqual(result["pendingReviewers"], ["B"])
        self.assertEqual(result["bundles"][0]["reportedBy"], ["A"])
        self.assertEqual(result["state"], "partial")
        self.assertFalse(result["autoApproved"])

    def test_union_requires_independent_matching_inputs(self):
        runs = {"A": self.run_for("A", "R1"), "B": self.run_for("B", "R2")}
        result = self.integrate(runs)
        self.assertEqual(len(result["bundles"]), 2)
        self.assertEqual(result["state"], "awaiting_human_review")
        self.assertEqual(result["manifests"]["A"]["inputDigest"], result["manifests"]["B"]["inputDigest"])
        runs["B"]["manifest"]["peerConclusionIncluded"] = True
        with self.assertRaises(review.ReviewError):
            self.integrate(runs)

    def test_foreign_target_and_unauthorized_material_are_rejected(self):
        run = self.run_for("B", "R1")
        run["findings"][0]["targetKey"] = "other"
        with self.assertRaises(review.ReviewError):
            self.integrate({"B": run})
        with self.assertRaises(review.ReviewError):
            review.integrate_independent_reviews(self.plan, self.key, ["U3"], ["spec"], {})
        with self.assertRaises(review.ReviewError):
            review.integrate_independent_reviews(dict(self.plan, profileId="other"), self.key, ["U1"], ["spec"], {})

    def test_empty_review_requires_a_valid_manifest(self):
        b = self.run_for("B", "R1")
        b["findings"] = []
        self.assertEqual(self.integrate({"B": b})["pendingReviewers"], ["A"])
        del b["manifest"]
        with self.assertRaises(review.ReviewError):
            self.integrate({"B": b})


if __name__ == "__main__":
    unittest.main()
