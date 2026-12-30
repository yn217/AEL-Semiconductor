import json
from pathlib import Path
import unittest

from interaction_cases import classify_interaction_pairs, resource_pair_state
from interaction_preview import relation_pairs


class CanonicalOccurrenceResourcesTest(unittest.TestCase):
    def test_canonical_labels_and_transactions_are_used(self):
        path = Path(__file__).resolve().parents[1] / "contracts/combination-schema-cases.json"
        cases = json.loads(path.read_text(encoding="utf8"))["cases"]
        records = [c["record"] for c in cases if c["valid"]]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        operations = {r["id"]: r for r in records if r["kind"] == "OperationDefinition"}
        pairs = classify_interaction_pairs(case, operations)["pairs"]
        self.assertEqual(pairs[0]["resource"], "same")
        matrix = relation_pairs(case)
        self.assertTrue(any(p["left"]["transactionRef"] and p["right"]["transactionRef"] for p in matrix))
        self.assertTrue(any(p["resource"] == "same" for p in matrix))

    def test_coordinate_aliases_are_shared_by_pair_and_review_views(self):
        path = Path(__file__).resolve().parents[1] / "contracts/combination-schema-cases.json"
        records = [c["record"] for c in json.loads(path.read_text(encoding="utf8"))["cases"] if c["valid"]]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        operations = {r["id"]: r for r in records if r["kind"] == "OperationDefinition"}
        case["resourceBindings"] = [
            dict(label="A", resourceRef="port", coordinates={"index": 0}),
            dict(label="B", resourceRef="port", coordinates={"index": 0}),
        ]
        case["resourceRelations"] = []
        for i, occurrence in enumerate(case["occurrences"]):
            occurrence.pop("resourceLabels", None)
            occurrence["resourceLabel"] = "A" if i == 0 else "B"
        pairs = classify_interaction_pairs(case, operations)["pairs"]
        self.assertEqual(pairs[0]["resource"], "same")
        self.assertTrue(all(p["resource"] == "same" for p in relation_pairs(case)))

    def test_multiple_resources_do_not_collapse_mixed_relations(self):
        distinct = {frozenset(("Q", "R"))}
        self.assertEqual(resource_pair_state(["Q"], ["R"], lambda x: x, distinct), "distinct")
        self.assertEqual(resource_pair_state(["Q", "R"], ["Q"], lambda x: x, distinct), "unknown")
