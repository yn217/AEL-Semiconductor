from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import implicit_gap as ig

SRC = ("REQ-MSHR-003", "REQ-MSHR-005", "REQ-MSHR-006")


def probe(obs="respond_list"):
    return dict(targetKey="MSHR", scopeDigest="s1", caseRef="merge+refill", observableRef=obs,
                phase="same_edge", viewpoint="priority", requiredSourceRefs=list(SRC), assumptionRefs=[])


def rule(id, expected="include", kind="direct", applies=True, obs="respond_list", **kw):
    return dict(id=id, observableRef=obs, phase="same_edge", origin="requirement", kind=kind,
                applies=applies, expected=expected, sourceAnchorRef="A-" + id, **kw)


class ImplicitGapTest(unittest.TestCase):
    def cls(self, rules, inspected=SRC, p=None):
        return ig.classify(p or probe(), rules, inspected, "v1")

    def test_normal_control_not_false_positive(self):
        f = self.cls([rule("R6")])
        self.assertEqual(f["classification"], "defined_direct")
        self.assertEqual(f["sourceAnchorRefs"], ["A-R6"])

    def test_derived_from_general_rules(self):
        self.assertEqual(self.cls([rule("R3", kind="general"), rule("R5", kind="general")])["classification"],
                         "defined_derived")

    def test_mutation_missing_candidate_is_not_confirmed(self):
        f = self.cls([])
        self.assertEqual(f["classification"], "missing_candidate")
        self.assertEqual((f["review"], f["humanConfirmed"]), ("candidate", False))

    def test_unsearched_material_is_incomplete_not_missing(self):
        f = self.cls([], inspected=SRC[:2])
        self.assertEqual((f["classification"], f["missingUnits"]), ("incomplete_search", ["REQ-MSHR-006"]))

    def test_undecided_applicability_is_incomplete(self):
        self.assertEqual(self.cls([rule("R7", applies=None)])["classification"], "incomplete_search")
        self.assertEqual(self.cls([rule("R7", applies="false")])["classification"], "incomplete_search")

    def test_conflict_and_duplicate(self):
        f = self.cls([rule("R1"), rule("R2", expected="exclude")])
        self.assertEqual((f["classification"], f["alternativeInterpretations"]),
                         ("conflict_candidate", ["exclude", "include"]))
        self.assertEqual(self.cls([rule("R1"), rule("R2")])["classification"], "defined_direct")

    def test_ambiguous_interpretations(self):
        f = self.cls([rule("R1", interpretation="a"), rule("R2", expected="exclude", interpretation="b")])
        self.assertEqual(f["classification"], "ambiguous")

    def test_other_observable_not_covered_by_defined_one(self):
        f = self.cls([rule("R6")], p=probe(obs="free_slot"))
        self.assertEqual(f["classification"], "missing_candidate")

    def test_rtl_origin_rejected_and_bad_probe(self):
        with self.assertRaises(ValueError):
            self.cls([dict(rule("X"), origin="rtl")])
        with self.assertRaises(ValueError):
            ig.classify({}, [], SRC, "v1")

    def test_register_counts_separately(self):
        out = ig.register([probe(), probe(obs="free_slot")], [rule("R6")], SRC, "v1")
        self.assertEqual((out["counts"]["defined_direct"], out["counts"]["missing_candidate"], out["total"]), (1, 1, 2))
        self.assertEqual(len(out["candidates"]), 1)


if __name__ == "__main__":
    unittest.main()
