from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from transaction_ordering import CATEGORIES, register_candidates, map_obligations, summarize, stale_candidates

A = ["ANCHOR-1"]


def reg(**kw):
    return register_candidates("TC1", "P1", "snap1", **kw)


class OrderingExplorationTest(unittest.TestCase):
    def test_all_seven_categories_default_to_unknown(self):
        rows = reg()
        self.assertEqual([r["category"] for r in rows], list(CATEGORIES))
        self.assertEqual(len(rows), 7)
        self.assertTrue(all(r["applicability"] == "unknown" and r["progress"] == "not_started" for r in rows))

    def test_unexplored_differs_from_excluded(self):
        rows = reg(declarations={"timeout": dict(applicability="applicable"),
                                 "reset_x_stall": dict(applicability="not_applicable", sourceAnchors=A)})
        by = {r["category"]: r for r in rows}
        self.assertEqual(by["timeout"]["progress"], "unexplored")
        self.assertEqual(by["reset_x_stall"]["progress"], "excluded")
        s = summarize(map_obligations(rows, []))
        self.assertEqual((s["unexplored"], s["notApplicable"], s["unknown"]), (1, 1, 5))
        self.assertFalse(s["complete"])

    def test_exclusion_without_basis_rejected(self):
        with self.assertRaises(ValueError):
            reg(declarations={"timeout": dict(applicability="not_applicable")})
        with self.assertRaises(ValueError):
            reg(declarations={"timeout": dict(applicability="not_applicable", sourceAnchors=[])})

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            reg(declarations={"bogus": dict(applicability="applicable")})
        with self.assertRaises(ValueError):
            reg(declarations={"timeout": dict(applicability="maybe")})
        with self.assertRaises(ValueError):
            reg(explored=["timeout"])  # unknown applicability cannot be explored
        with self.assertRaises(ValueError):
            register_candidates("bad id", "P1", "s")
        with self.assertRaises(ValueError):
            register_candidates("TC1", "P1", "")

    def test_obligation_mapping_is_explicit_and_profile_local(self):
        decl = {c: dict(applicability="applicable") for c in CATEGORIES}
        rows = reg(declarations=decl, explored=CATEGORIES)
        obs = [dict(id="OB1", profileId="P1", snapshotId="snap1", orderingCategories=["timeout"]),
               dict(id="OLD", profileId="P1", snapshotId="snap0", orderingCategories=["timeout"]),
               dict(id="OB2", profileId="P2", orderingCategories=["order_inversion"]),
               dict(id="timeout-named", profileId="P1")]
        by = {r["category"]: r for r in map_obligations(rows, obs)}
        self.assertEqual(by["timeout"]["obligationIds"], ["OB1"])
        self.assertEqual(by["order_inversion"]["obligationMapping"], "unmapped")
        with self.assertRaises(ValueError):
            map_obligations(rows, [dict(id="OB3", profileId="P1", orderingCategories=["nope"])])

    def test_complete_only_when_explored_or_excluded_and_mapped(self):
        decl = {c: dict(applicability="applicable") for c in CATEGORIES[:-1]}
        decl[CATEGORIES[-1]] = dict(applicability="not_applicable", sourceAnchors=A)
        rows = reg(declarations=decl, explored=CATEGORIES[:-1])
        obs = [dict(id="OB1", profileId="P1", snapshotId="snap1", orderingCategories=list(CATEGORIES[:-1]))]
        self.assertTrue(summarize(map_obligations(rows, obs))["complete"])
        self.assertFalse(summarize(map_obligations(rows, []))["complete"])

    def test_profile_or_snapshot_change_marks_stale(self):
        rows = reg()
        self.assertEqual(stale_candidates(rows, "P1", "snap1"), [])
        self.assertEqual(len(stale_candidates(rows, "P1", "snap2")), 7)
        self.assertEqual(len(stale_candidates(rows, "P2", "snap1")), 7)


class RegistrationTest(unittest.TestCase):
    def rows(self):
        decl = {"timeout": dict(applicability="applicable"),
                "retry_x_response": dict(applicability="applicable"),
                "reset_x_stall": dict(applicability="applicable"),
                "multiple_in_flight": dict(applicability="not_applicable", sourceAnchors=A)}
        return reg(declarations=decl, explored=["retry_x_response"])

    def test_registers_unexplored_and_maps_obligations(self):
        from decision_table import ordering_candidate_rows
        from coverage_report import map_ordering_candidates_to_obligations
        rows, regs = ordering_candidate_rows("T1", "P1", "snap1", self.rows())
        self.assertEqual(set(regs), {"TC1:timeout", "TC1:reset_x_stall"})
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        result = map_ordering_candidates_to_obligations(regs, {"TC1:timeout": ["OB-1"]}, {"OB-1"})
        states = {r["candidateId"]: r["obligationState"] for r in result["rows"]}
        self.assertEqual(states, {"TC1:timeout": "mapped", "TC1:reset_x_stall": "unmapped"})
        self.assertEqual((result["counts"]["evaluated"], result["counts"]["passed"]), (0, 0))

    def test_unknown_explored_and_excluded_not_registered_but_stale_is(self):
        from decision_table import ordering_candidate_rows
        _, regs = ordering_candidate_rows("T1", "P1", "snap1", self.rows())
        self.assertNotIn("TC1:retry_x_response", regs)
        self.assertNotIn("TC1:multiple_in_flight", regs)
        self.assertNotIn("TC1:order_inversion", regs)
        _, stale_regs = ordering_candidate_rows("T1", "P1", "snap2", self.rows())
        self.assertIn("TC1:retry_x_response", stale_regs)
        self.assertNotIn("TC1:multiple_in_flight", stale_regs)

    def test_dangling_and_unregistered_mapping(self):
        from decision_table import ordering_candidate_rows
        from coverage_report import map_ordering_candidates_to_obligations
        _, regs = ordering_candidate_rows("T1", "P1", "snap1", self.rows())
        self.assertEqual(map_ordering_candidates_to_obligations(regs, {"TC1:timeout": ["OB-1"]}, set())["counts"]["mapped"], 0)
        with self.assertRaises(ValueError):
            map_ordering_candidates_to_obligations(regs, {"TC1:none": ["OB-1"]}, {"OB-1"})


if __name__ == "__main__":
    unittest.main()
