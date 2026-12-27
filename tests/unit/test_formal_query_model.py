import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import formal_query_model as q


class Interp(unittest.TestCase):
    def test_sat_reachability_is_candidate_only(self):
        r = q.interpret("reachability", "SAT", assumptions_consistent=True)
        self.assertTrue(r["valid"])
        self.assertIn("in model", r["meaning"])

    def test_unsat_invalid_when_assumptions_not_established(self):
        for c in (None, False):
            self.assertFalse(q.interpret("equivalence", "UNSAT", assumptions_consistent=c)["valid"])

    def test_assumption_unsat_is_contradiction(self):
        r = q.interpret("assumption_consistency", "UNSAT")
        self.assertTrue(r["valid"])
        self.assertIn("contradictory", r["meaning"])

    def test_undecided_never_valid(self):
        for res in ("UNKNOWN", "TIMEOUT", "ERROR", "CANCELED", "NOT_RUN"):
            self.assertFalse(q.interpret("safety_bmc", res, bound=5, assumptions_consistent=True)["valid"])

    def test_bmc_needs_bound_and_not_unbounded(self):
        self.assertFalse(q.interpret("safety_bmc", "UNSAT", assumptions_consistent=True)["valid"])
        r = q.interpret("safety_bmc", "UNSAT", bound=8, assumptions_consistent=True)
        self.assertTrue(r["valid"])
        self.assertFalse(r["unbounded"])
        self.assertEqual(r["bound"], 8)

    def test_unsat_without_defined_conclusion(self):
        self.assertFalse(q.interpret("overlap", "UNSAT", assumptions_consistent=True)["valid"])

    def test_unknown_values_raise(self):
        with self.assertRaises(ValueError):
            q.interpret("nope", "SAT")
        with self.assertRaises(ValueError):
            q.interpret("overlap", "PASS")


class Translation(unittest.TestCase):
    def test_unsupported_listed_and_needs_reason(self):
        errs, uns = q.audit_translation([dict(anchor="a1", construct="x", method="UNSUPPORTED", reason="dyn index")])
        self.assertEqual((errs, uns), ([], ["a1"]))
        errs, _ = q.audit_translation([dict(anchor="a1", construct="x", method="UNSUPPORTED")])
        self.assertTrue(errs)

    def test_bad_method_and_missing_anchor(self):
        errs, _ = q.audit_translation([dict(anchor="a", construct="c", method="HOLD"), dict(construct="c")])
        self.assertEqual(len(errs), 2)

    def test_applicability(self):
        self.assertEqual(q.proof_applicability([dict(method="EXACT")])["proof"], "ok")
        self.assertEqual(q.proof_applicability([dict(method="CONSERVATIVE_OVERAPPROX")])["witness"], "needs_replay")
        self.assertEqual(q.proof_applicability([dict(method="UNSUPPORTED")])["proof"], "not_applicable")
        self.assertEqual(q.proof_applicability([dict(method="UNDERAPPROX")])["proof"], "not_applicable")


class Coverage(unittest.TestCase):
    def test_remaining_and_denominator(self):
        c = q.coverage(["a", "b", "c", "d"], ["a", "b", "z"], ["a"], ["b", "q"])
        self.assertEqual((c["denominator"], c["processed"], c["approved"], c["excluded"]), (4, 2, 1, 1))
        self.assertEqual(c["remaining"], ["c", "d"])
        self.assertEqual(c["approvedRate"], 0.25)

    def test_zero_denominator_has_no_rate(self):
        c = q.coverage([], ["a"], [], [])
        self.assertIsNone(c["processedRate"])
        self.assertEqual(c["remaining"], [])


if __name__ == "__main__":
    unittest.main()
