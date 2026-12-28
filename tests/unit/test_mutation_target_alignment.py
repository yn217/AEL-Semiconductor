import unittest

from mutation_workbench import validate_target_alignment
from spec_mutation import mixed_blind_set


class MutationTargetAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.dataset = {
            "documents": [{"id": "mutant", "sha256": "changed"}, {"id": "other", "sha256": "other"}],
            "atoms": [{"id": "G1", "documentId": "mutant"}, {"id": "G2", "documentId": "other"}],
        }
        self.alignment = {"groups": [
            {"goldIds": ["G1"], "predictionIds": ["P1"], "verdict": "FULL"},
            {"goldIds": ["G2"], "predictionIds": ["P2"], "verdict": "FULL"},
        ]}
        self.report = {"score": {"matchedGold": ["G1", "G2"], "missedGold": []}}

    def validate(self, outcome, refs, pairs):
        validate_target_alignment(outcome, refs, pairs, self.report, self.dataset, self.alignment, "changed")

    def test_correct_target_and_pair(self):
        self.validate("KILLED", ["G1"], [{"expectedRef": "G1", "predictionId": "P1"}])

    def test_unrelated_prediction_and_document_rejected(self):
        with self.assertRaises(ValueError):
            self.validate("KILLED", ["G1"], [{"expectedRef": "G1", "predictionId": "P2"}])
        with self.assertRaises(ValueError):
            self.validate("KILLED", ["G2"], [{"expectedRef": "G2", "predictionId": "P2"}])

    def test_survival_requires_missed_target(self):
        with self.assertRaises(ValueError):
            self.validate("SURVIVED", ["G1"], [])
        self.report["score"] = {"matchedGold": ["G2"], "missedGold": ["G1"]}
        self.validate("SURVIVED", ["G1"], [])

    def test_clean_controls_cannot_reveal_evaluation_role(self):
        with self.assertRaises(ValueError):
            mixed_blind_set([], ["golden control"], 1)
        packages, key = mixed_blind_set([], ["Reset is active low."], 1)
        self.assertEqual(len(packages), 1)
        self.assertIsNone(key[packages[0]["packageId"]])


if __name__ == "__main__":
    unittest.main()
