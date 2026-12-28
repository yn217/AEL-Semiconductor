import copy
import unittest

import ai_spec_review as review


class ReviewScopeTest(unittest.TestCase):
    def setUp(self):
        self.plan = review.build_plan("S1", "P1", ["U1", "U2"], ["R1"])
        self.keys = review.issue_target_keys(self.plan, applicability={("U1", "SR-04"): "applicable"})
        self.key = next(k for k in self.keys if k["targetId"] == "U1" and k["ruleId"] == "SR-04")

    def test_plan_scope_and_rule_expansion_cannot_be_ambiguous(self):
        with self.assertRaises(ValueError):
            review.build_plan("S1", "P1", ["U1"], ["U1"])
        with self.assertRaises(ValueError):
            review.issue_target_keys(self.plan, applicability={("U3", "SR-04"): "applicable"})
        with self.assertRaises(ValueError):
            review.issue_target_keys(self.plan, case_scoped_rules={"SR-04"},
                                     expectation_scoped_rules={"SR-04"})
        self.assertTrue(review.validate_plan(dict(self.plan, id="RP-forged")))

    def test_reviewers_receive_identical_independent_inputs_and_cannot_switch_targets(self):
        seen = []

        def a(payload):
            seen.append(copy.deepcopy(payload))
            payload["sourceUnits"].append("injected")
            return []

        def b(payload):
            seen.append(copy.deepcopy(payload))
            return []

        result = review.run_two_stage(self.plan, iter(self.keys), a, b, self.key["keyId"], "SR-04",
                                      iter(["U1", "U2"]), iter(["spec"]))
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(result["integration"]["state"], "awaiting_human_review")
        foreign = dict(targetKey=next(k["keyId"] for k in self.keys
                                      if k["targetId"] == "U2" and k["ruleId"] == "SR-04"),
                       ruleId="SR-04", classification="no_finding_candidate", affectedRefs=[],
                       sourceAnchorRefs=[], searchScope=["U1"], missingUnits=[], rationale="x")
        with self.assertRaises(review.ReviewError):
            review.run_two_stage(self.plan, self.keys, lambda _: [foreign], b, self.key["keyId"],
                                 "SR-04", ["U1"], ["spec"])

    def test_unretrieved_scope_cannot_be_reported_as_complete(self):
        finding = dict(targetKey=self.key["keyId"], ruleId="SR-04", classification="no_finding_candidate",
                       affectedRefs=["R1"], sourceAnchorRefs=["A1"], searchScope={"units": ["U1", "U2"]},
                       missingUnits=[], rationale="checked")
        before = copy.deepcopy(finding)
        _, manifest = review.reviewer_input("A", self.key["keyId"], "SR-04", ["U1"], ["spec"])
        result = review.integrate_independent_reviews(self.plan, self.key, ["U1"], ["spec"],
                                                       {"A": {"manifest": manifest, "findings": [finding]}})
        f = result["bundles"][0]["findings"]["A"][0]
        self.assertEqual((f["classification"], f["missingUnits"]), ("incomplete_search", ["U2"]))
        self.assertEqual((result["state"], result["unretrievedUnits"]), ("partial", ["U2"]))
        self.assertEqual(finding, before)
        claim = dict(finding, searchScope={"all": True})
        result = review.integrate_independent_reviews(self.plan, self.key, ["U1", "U2"], ["spec"],
                                                       {"A": {"manifest": review.reviewer_input(
                                                           "A", self.key["keyId"], "SR-04",
                                                           ["U1", "U2"], ["spec"])[1], "findings": [claim]}})
        self.assertEqual(result["bundles"][0]["findings"]["A"][0]["classification"], "incomplete_search")

    def test_evidence_and_approval_are_bound_to_real_context(self):
        spec = {"snapshotId": "S1", "profileId": "P1", "text": "first\nsecond"}
        self.assertEqual(review.validate_finding_evidence(
            {"snapshotId": "S1", "profileId": "P1", "sourceAnchorRefs": [{"line": 2, "text": "second"}]}, spec), [])
        for finding in ({"snapshotId": "S1", "profileId": "P2", "sourceAnchorRefs": [{"line": 2}]},
                        {"snapshotId": "S1", "profileId": "P1", "sourceAnchorRefs": []},
                        {"snapshotId": "S1", "profileId": "P1", "sourceAnchorRefs": [{"line": 2, "text": "first"}]}):
            self.assertTrue(review.validate_finding_evidence(finding, spec))
        candidate = review.register_candidate({"status": "approved", "confirmed": True, "reviewActor": "AI",
                                                "proposedDisposition": "approved"})
        self.assertEqual(candidate["status"], "candidate")
        self.assertFalse(candidate["confirmed"])
        self.assertNotIn("reviewActor", candidate)
        self.assertEqual(review.review_verdict("", "", human_approved=True), "unknown")

    def test_fifo_negation_is_not_positive_priority(self):
        findings = review.review_spec_text("FIFO full時、同時のread/writeではreadを優先しない。")
        self.assertTrue(findings)
        self.assertNotEqual(findings[0]["classification"], "no_finding_candidate")
        self.assertEqual(review.review_spec_text("FIFO full時、同時のread/writeではreadを優先しwriteは受理しない。"), [])


if __name__ == "__main__":
    unittest.main()
