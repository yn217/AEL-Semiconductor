import copy
import json
from pathlib import Path
import unittest

from gui_obligation_ledger import load, validate
from gui_acceptance_gate import coverage


class GuiObligationLedgerTest(unittest.TestCase):
    def test_every_scenario_step_and_exception_has_a_resolvable_obligation(self):
        root = Path(__file__).resolve().parents[2]
        source = json.loads((root / "tests/contracts/gui-work-scenarios.json").read_text(encoding="utf-8"))
        ledger = load()
        anchors = {o["sourceAnchor"] for o in ledger["obligations"]}
        for i, scenario in enumerate(source["scenarios"]):
            for field in ("steps", "panes", "exceptions", "preserved"):
                for j, _ in enumerate(scenario[field]):
                    self.assertIn(f"tests/contracts/gui-work-scenarios.json#/scenarios/{i}/{field}/{j}", anchors)

    def test_source_inventory_is_provisional_and_not_executed(self):
        ledger = load()
        self.assertTrue(ledger["provisional"])
        self.assertIn("GUI-002", ledger["unreviewed"]["specIssues"])
        self.assertTrue(all("#/scenarios/" in o["sourceAnchor"] or "#/common/" in o["sourceAnchor"]
                            for o in ledger["obligations"]))
        first = [o for o in ledger["obligations"] if o["workflowId"] == "SC-01"]
        self.assertTrue(any(o["ruleId"] == "step-0" and "/steps/0" in o["sourceAnchor"] for o in first))
        self.assertTrue(any(o["ruleId"] == "exception-1" for o in first))
        self.assertTrue(any(o["ruleId"] == "common-noStaleResultApplied" for o in first))
        result = coverage(ledger["obligations"], [], provisional=ledger["provisional"])
        self.assertEqual(result["passRate"], 0)

    def test_modified_expectation_and_duplicate_are_rejected(self):
        ledger = copy.deepcopy(load())
        ledger["obligations"][0]["expected"] = "PASS"
        ledger["obligations"].append(ledger["obligations"][0])
        errors = validate(ledger)
        self.assertTrue(any("duplicate" in error for error in errors))
        self.assertTrue(any("source expectations" in error for error in errors))
