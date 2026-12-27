import copy
import json
import pathlib
import unittest

DATA = json.loads((pathlib.Path(__file__).resolve().parents[1] / "contracts" / "gui-work-scenarios.json").read_text(encoding="utf-8"))

# issue #595 section 6: start, steps, required info, branches, exception handling, end.
ITEM_FIELDS = {"開始条件": "start", "操作手順": "steps", "必要情報": "panes",
               "判断分岐": "branches", "異常時の処理": "exceptions", "終了条件": "end"}


def missing(scenarios, field):
    return [s["id"] for s in scenarios if not s.get(field)]


class GuiWorkScenarioItems(unittest.TestCase):
    def test_twenty_scenarios_in_order(self):
        self.assertEqual([s["id"] for s in DATA["scenarios"]], [f"SC-{i:02d}" for i in range(1, 21)])

    def test_present_items_complete_for_every_scenario(self):
        for label, field in ITEM_FIELDS.items():
            if field == "branches":
                continue
            with self.subTest(item=label):
                self.assertEqual(missing(DATA["scenarios"], field), [])

    def test_steps_and_exceptions_are_lists_of_text(self):
        for s in DATA["scenarios"]:
            for field in ("steps", "exceptions", "panes"):
                self.assertIsInstance(s[field], list)
                self.assertTrue(all(isinstance(x, str) and x.strip() for x in s[field]), (s["id"], field))

    def test_detects_a_removed_item(self):
        broken = copy.deepcopy(DATA["scenarios"])
        broken[3]["exceptions"] = []
        del broken[7]["end"]
        self.assertEqual(missing(broken, "exceptions"), ["SC-04"])
        self.assertEqual(missing(broken, "end"), ["SC-08"])

    def test_status_is_not_claimed_executed(self):
        self.assertEqual(DATA["status"], "test-design-not-executed")

    @unittest.expectedFailure
    def test_decision_branches_defined_for_every_scenario(self):
        # No branch data exists; writing it needs product decisions not in the spec.
        self.assertEqual(missing(DATA["scenarios"], "branches"), [])


if __name__ == "__main__":
    unittest.main()
