import unittest

from sael.core.configuration_contract import dependency_order, resolve


class ConfigurationDependencyComponentsTest(unittest.TestCase):
    def test_independent_values_survive_cycles_and_bad_expressions(self):
        parameters = {
            "BASE": dict(type="UInt", default=4),
            "NEXT": dict(type="UInt", derivedExpr="BASE + 1"),
            "A": dict(type="UInt", derivedExpr="B + 1"),
            "B": dict(type="UInt", derivedExpr="A + 1"),
            "BAD": dict(type="UInt", derivedExpr="("),
            "MISSING": dict(type="UInt", derivedExpr="ABSENT + 1"),
        }
        graph = dependency_order(parameters)
        self.assertEqual(graph["status"], "cycle")
        self.assertEqual(set(graph["partialOrder"]), {"BASE", "NEXT"})
        self.assertEqual(graph["invalidExpressions"], ["BAD"])
        self.assertEqual(graph["unresolvedRefs"], {"MISSING": ["ABSENT"]})
        result = resolve(parameters)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["values"], {"BASE": 4, "NEXT": 5})
        self.assertEqual(result["parameters"]["A"]["legalStatus"], "unknown")

    def test_invalid_expression_never_claims_order_is_complete(self):
        graph = dependency_order({"X": dict(derivedExpr="(")})
        self.assertEqual(graph["status"], "unknown")
        self.assertEqual(graph["blocked"], ["X"])
