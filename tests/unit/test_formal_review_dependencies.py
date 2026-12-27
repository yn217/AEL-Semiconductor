from types import SimpleNamespace
import unittest

from model_loader import Model


class FormalReviewDependenciesTest(unittest.TestCase):
    def test_nested_rule_and_operation_evidence_bind_review(self):
        records = {
            "DT": dict(kind="DecisionTable", sourceAnchorRefs=[],
                       rules=[dict(sourceAnchorRefs=["A"], priorityAnchorRefs=["B"])]),
            "IC": dict(kind="InteractionCase", sourceAnchorRefs=[], domainRef="CLK",
                       occurrences=[dict(operationId="OP")], resourceBindings=[]),
            "OP": dict(kind="OperationDefinition", sourceAnchorRefs=[], resourceRefs=[],
                       phases=[dict(domainRef="CLK", sourceAnchorRefs=["C"])]),
        }
        model = SimpleNamespace(records=records)
        self.assertEqual(set(Model.review_dependencies(model, "DT")), {"A", "B"})
        self.assertEqual(set(Model.review_dependencies(model, "IC")), {"CLK", "OP", "C"})
