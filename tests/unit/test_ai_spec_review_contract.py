import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_spec_review as review


class ReviewContractTest(unittest.TestCase):
    def finding(self, **changes):
        return dict(dict(targetKey="K", ruleId="SR-01", classification="no_finding_candidate",
                         affectedRefs=["R1"], sourceAnchorRefs=["A1"], searchScope={"units": ["U1", "U2"]},
                         missingUnits=[], rationale="Reviewed source", alternativeInterpretations=[],
                         proposedDisposition="human_review"), **changes)

    def test_auxiliary_rules_have_checkable_metadata_and_are_required(self):
        proposal = review.propose_auxiliary_rule_set()
        aux = [rule for rule in proposal if rule["origin"] == "doc80-auxiliary"]
        self.assertEqual(len(aux), 10)
        for rule in aux:
            self.assertTrue(rule["requiredMaterials"])
            self.assertNotEqual(rule["methods"], ["unknown"])
            self.assertNotEqual(rule["completion"], "unknown")
        self.assertTrue(review.validate_library([r for r in review.RULES if r["id"] != "AUX-ORDER"]))
        self.assertNotEqual(review.rule_set_version(proposal), review.rule_set_version())

    def test_unfetched_scope_prevents_no_finding(self):
        result = review.normalize_finding(self.finding(), fetched_units=["U1"])
        self.assertTrue(result["ok"])
        finding = result["finding"]
        self.assertEqual(finding["classification"], "incomplete_search")
        self.assertEqual(finding["missingUnits"], ["U2"])
        self.assertFalse(finding["confirmed"])
        result = review.normalize_finding(self.finding(), fetched_units=["U1", "U2"])
        self.assertEqual(result["finding"]["classification"], "no_finding_candidate")

    def test_malformed_and_out_of_plan_references_are_rejected(self):
        plan = review.build_plan("S", "P", ["U1"], ["R1"])
        for changes in (dict(missingUnits=[None]), dict(sourceAnchorRefs=[" "]),
                        dict(affectedRefs=["R1", "R1"]), dict(searchScope={"units": ["U2"]})):
            self.assertFalse(review.normalize_finding(self.finding(**changes), plan=plan)["ok"])
        result = review.normalize_finding(self.finding(searchScope={"units": []}))
        self.assertEqual(result["finding"]["classification"], "incomplete_search")


if __name__ == "__main__":
    unittest.main()
