import unittest
from sael.source.model_loader import Model


class RequirementReferenceKindsTest(unittest.TestCase):
    def test_obligation_requires_acceptance_field(self):
        model = Model.__new__(Model)
        requirement = dict(kind="Requirement", acceptance=[dict(id="AC-1")],
                           preconditions=[dict(id="PRE-1")])
        model.records = {"REQ-1": requirement}
        diagnostics = []
        model.report = lambda *args: diagnostics.append(args)
        self.assertIs(model.ref("OB-1", "REQ-1", "Requirement", "AC-1", "acceptance"), requirement)
        self.assertIsNone(model.ref("OB-1", "REQ-1", "Requirement", "PRE-1", "acceptance"))
        self.assertIsNone(model.ref("OB-1", "REQ-1", "Requirement", "MISSING", "acceptance"))
        self.assertEqual([d[0] for d in diagnostics], ["REF-001", "REF-001"])
