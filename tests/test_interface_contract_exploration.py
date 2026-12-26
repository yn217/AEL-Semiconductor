from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interface_contract_exploration import explore, summarize, CATEGORIES, EXPECTATIONS

FULL = ["valid", "ready", "payload", "reset", "id", "response", "ordering"]


def channel(**kw):
    return dict(id="CH0", profile="P", features=FULL, **kw)


class ExplorationTest(unittest.TestCase):
    def test_registration_checks_full_inventory_and_requires_profile(self):
        items = explore([channel()], 'P', registrations={'CH0:id': 'C1', 'CH0:reset': 'C2'},
                        known_combinations=iter(['C1', 'C2']))
        self.assertEqual(sum(i['status'] == 'registered' for i in items), 2)
        with self.assertRaises(ValueError):
            explore([dict(id='CH0')], None)

    def test_all_categories_listed_and_unexplored_by_default(self):
        items = explore([channel()], "P")
        self.assertEqual({i["category"] for i in items}, set(CATEGORIES))
        self.assertTrue(all(i["status"] == "unexplored" and not i["behaviorVerified"] for i in items))

    def test_expectations_separate_and_unknown_without_clause(self):
        clauses = {"valid_ready": {"accept": dict(value="valid&&ready", sourceAnchors=["A1"])}}
        item = explore([channel(clauses=clauses)], "P")[0]
        self.assertEqual(set(item["expectations"]), set(EXPECTATIONS))
        self.assertEqual(item["expectations"]["accept"]["status"], "stated")
        for kind in ("stability", "completion", "error"):
            self.assertEqual(item["expectations"][kind]["status"], "unknown")
            self.assertIsNone(item["expectations"][kind]["value"])

    def test_clause_without_anchor_stays_unknown(self):
        clauses = {"valid_ready": {"accept": dict(value="x", sourceAnchors=[])}}
        self.assertEqual(explore([channel(clauses=clauses)], "P")[0]["expectations"]["accept"]["status"], "unknown")

    def test_missing_feature_is_unknown_not_not_applicable(self):
        items = {i["category"]: i for i in explore([dict(id="C", profile="P", features=["valid", "ready"])], "P")}
        self.assertEqual(items["id"]["status"], "unknown")
        self.assertEqual(items["id"]["missingFeatures"], ["id"])
        self.assertEqual(items["valid_ready"]["status"], "unexplored")

    def test_not_applicable_requires_reason_and_anchor(self):
        with self.assertRaises(ValueError):
            explore([channel()], "P", not_applicable={"CH0:id": dict(reason="", sourceAnchors=["A"])})
        with self.assertRaises(ValueError):
            explore([channel()], "P", not_applicable={"CH0:id": dict(reason="no ids", sourceAnchors=[])})
        items = explore([channel()], "P", not_applicable={"CH0:id": dict(reason="no ids", sourceAnchors=["A"])})
        self.assertEqual([i for i in items if i["category"] == "id"][0]["status"], "not_applicable")

    def test_registration_and_obligation_mapping(self):
        items = explore([channel()], "P", registrations={"CH0:reset": "COMB-1", "CH0:id": "COMB-2"},
                        obligations={"OB1"}, obligation_map={"CH0:reset": ["OB1"]})
        summary = summarize(items)
        self.assertEqual(summary["counts"]["registered"], 2)
        self.assertEqual(summary["unmapped"], ["CH0:id"])
        self.assertFalse(summary["complete"])

    def test_errors(self):
        with self.assertRaises(ValueError):
            explore([channel()], "OTHER")
        with self.assertRaises(ValueError):
            explore([channel(), channel()], "P")
        with self.assertRaises(ValueError):
            explore([dict(id="bad id", profile="P")], "P")
        with self.assertRaises(ValueError):
            explore([channel()], "P", obligation_map={"CH0:reset": ["NOPE"]})
        with self.assertRaises(ValueError):
            explore([channel()], "P", registrations={"CH9:reset": "C"})


class IntegrationTest(unittest.TestCase):
    def test_register_in_decision_table_and_map_to_obligations(self):
        from decision_table import interface_candidate_rows
        from coverage_report import map_interface_candidates_to_obligations
        na = {"CH0:id": dict(reason="no ids", sourceAnchors=["A"])}
        items = explore([channel()], "P", not_applicable=na)
        rows, regs = interface_candidate_rows("T1", "P", items)
        self.assertNotIn("CH0:id", regs)
        self.assertEqual(len(rows), len(items) - 1)
        self.assertTrue(all(r["verified"] is False and r["specificationState"] == "unknown" for r in rows))
        items = explore([channel()], "P", registrations=regs, not_applicable=na,
                        known_combinations={r["id"] for r in rows})
        self.assertEqual(summarize(items)["counts"]["registered"], len(rows))
        mapped = map_interface_candidates_to_obligations(
            items, {regs["CH0:reset"]: ["OB1"], regs["CH0:valid_ready"]: ["NOPE"]}, {"OB1"})
        self.assertEqual(mapped["obligationMap"], {"CH0:reset": ["OB1"]})
        self.assertEqual(mapped["counts"]["passed"], 0)
        final = explore([channel()], "P", registrations=regs, not_applicable=na,
                        obligations={"OB1"}, obligation_map=mapped["obligationMap"])
        self.assertNotIn("CH0:reset", summarize(final)["unmapped"])
        self.assertIn("CH0:valid_ready", summarize(final)["unmapped"])

    def test_unknown_candidates_are_not_registered(self):
        from decision_table import interface_candidate_rows
        items = explore([dict(id="C", profile="P", features=["valid", "ready"])], "P")
        _, regs = interface_candidate_rows("T1", "P", items)
        self.assertNotIn("C:id", regs)

    def test_registration_to_nonexistent_combination_rejected(self):
        with self.assertRaises(ValueError):
            explore([channel()], "P", registrations={"CH0:reset": "FAKE"}, known_combinations={"REAL"})


if __name__ == "__main__":
    unittest.main()
