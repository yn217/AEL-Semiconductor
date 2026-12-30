import tests  # checkout bootstrap
import unittest
from sael.verification.implementation_obligation_coverage import report


class CoverageTest(unittest.TestCase):
    def test_union_and_independent_review(self):
        evidence = [dict(obligationIds=["a", "b"], role="ASSERTION", current=True,
                         linked=True, semanticMatch=True),
                    dict(obligationIds=["c"], role="ASSERTION", current=False,
                         linked=True, semanticMatch=True)]
        result = report(dict(a="temporal", b="temporal", c="temporal", d="unknown"),
                        evidence, ["a", "c"], ["d"])
        self.assertEqual(result["implemented"], ["a", "b"])
        self.assertEqual(result["approved"], ["a"])
        self.assertEqual(result["remaining"], ["b", "c"])
        self.assertEqual(result["unknownKinds"], ["d"])

    def test_empty_denominator(self):
        self.assertIsNone(report({}, [], [], [])["implemented_rate"])


if __name__ == "__main__":
    unittest.main()
