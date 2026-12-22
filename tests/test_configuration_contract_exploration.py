from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import configuration_exploration as ce


def by(result, kind, subject):
    return next(c for c in result["candidates"] if c["kind"] == kind and c["subjectRef"] == subject)


DEPTH = dict(id="DEPTH", legalDomain=dict(min=1, max=16), defaultValue=8)


class ExplorationTests(unittest.TestCase):
    def test_boundaries_default_and_non_pow2(self):
        r = ce.explore([DEPTH])
        self.assertEqual(by(r, "min", "DEPTH")["bindings"], {"DEPTH": 1})
        self.assertEqual(by(r, "max", "DEPTH")["bindings"], {"DEPTH": 16})
        self.assertEqual(by(r, "default", "DEPTH")["bindings"], {"DEPTH": 8})
        self.assertEqual(by(r, "non_power_of_two", "DEPTH")["bindings"], {"DEPTH": 3})
        self.assertEqual(by(r, "below_min", "DEPTH")["legalStatus"], "illegal")
        self.assertEqual(by(r, "above_max", "DEPTH")["bindings"], {"DEPTH": 17})
        self.assertEqual(by(r, "min", "DEPTH")["legalStatus"], "legal")

    def test_unbounded_or_missing_is_unknown_not_invented(self):
        r = ce.explore([dict(id="W", legalDomain={})])
        for kind in ("min", "max", "default", "non_power_of_two"):
            c = by(r, kind, "W")
            self.assertEqual((c["legalStatus"], c["explorationStatus"], c["bindings"]),
                             ("unknown", "not_applicable", {}))
        self.assertEqual(by(r, "default", "W")["notApplicableReason"], "default_undefined")

    def test_no_non_pow2_in_domain(self):
        r = ce.explore([dict(id="P", legalDomain=dict(min=1, max=2), defaultValue=1)])
        self.assertEqual(by(r, "non_power_of_two", "P")["notApplicableReason"],
                         "no_non_power_of_two_in_domain")

    def test_unexplored_vs_not_applicable_vs_explored(self):
        r = ce.explore([DEPTH, dict(id="X", legalDomain={})], evaluated={"cfg:DEPTH:min"})
        self.assertEqual(by(r, "min", "DEPTH")["explorationStatus"], "explored")
        self.assertEqual(by(r, "max", "DEPTH")["explorationStatus"], "unexplored")
        self.assertEqual(by(r, "max", "X")["explorationStatus"], "not_applicable")

    def test_enable_disable(self):
        r = ce.explore([dict(id="EN", typeRef="enable")])
        self.assertEqual(by(r, "enable", "EN")["bindings"], {"EN": 1})
        self.assertEqual(by(r, "disable", "EN")["bindings"], {"EN": 0})

    def test_dependency_and_cycle(self):
        w = dict(id="AW", legalDomain=dict(min=1, max=4), defaultValue=2, dependencyRefs=["DEPTH"])
        r = ce.explore([DEPTH, w])
        c = by(r, "dependency_max", "AW.DEPTH")
        self.assertEqual((c["bindings"], c["derivedParameterRefs"]), ({"DEPTH": 16}, ["AW"]))
        r = ce.explore([dict(id="A", dependencyRefs=["B"]), dict(id="B", dependencyRefs=["A"])])
        self.assertEqual(r["diagnostics"][0]["code"], "invalid_dependency")
        self.assertFalse([c for c in r["candidates"] if c["kind"].startswith("dependency")])
        with self.assertRaises(ValueError):
            ce.dependency_order([dict(id="A", dependencyRefs=["Z"])])

    def test_forbidden_combination_and_unevaluable_predicate(self):
        r = ce.explore([DEPTH], [dict(id="K1", forbidden=[{"DEPTH": 1, "AW": 4}])])
        self.assertEqual(by(r, "forbidden_combination", "K1.0")["legalStatus"], "illegal")
        r = ce.explore([DEPTH], [dict(id="K2", predicateRef="p")])
        self.assertEqual(by(r, "min", "DEPTH")["legalStatus"], "unknown")
        self.assertEqual(by(r, "below_min", "DEPTH")["legalStatus"], "illegal")

    def test_same_definition_instances(self):
        inst = [dict(id="u0", definitionRef="fifo", bindings={"DEPTH": 1}),
                dict(id="u1", definitionRef="fifo", bindings={"DEPTH": 3}),
                dict(id="s0", definitionRef="solo"),
                dict(id="d0", definitionRef="dup", bindings={"D": 1}),
                dict(id="d1", definitionRef="dup", bindings={"D": 1})]
        r = ce.explore([], instances=inst)
        c = by(r, "same_definition_instances", "fifo")
        self.assertEqual(c["explorationStatus"], "unexplored")
        self.assertEqual(c["instanceRefs"], ["u0", "u1"])
        self.assertEqual(by(r, "same_definition_instances", "solo")["notApplicableReason"], "single_instance")
        self.assertEqual(by(r, "same_definition_instances", "dup")["notApplicableReason"],
                         "identical_bindings")

    def test_obligation_mapping(self):
        obs = [dict(id="OB1", parameterRefs=["DEPTH"], candidateKinds=["min"]),
               dict(id="OB2", parameterRefs=["DEPTH"])]
        r = ce.explore([DEPTH], obligations=obs)
        self.assertEqual(by(r, "min", "DEPTH")["obligationRefs"], ["OB1", "OB2"])
        self.assertEqual(by(r, "max", "DEPTH")["obligationRefs"], ["OB2"])
        self.assertEqual(by(ce.explore([DEPTH]), "min", "DEPTH")["obligationStatus"], "unmapped")

    def test_duplicate_parameter_id(self):
        r = ce.explore([DEPTH, DEPTH])
        self.assertEqual(r["diagnostics"][0]["code"], "invalid_dependency")


if __name__ == "__main__":
    unittest.main()
