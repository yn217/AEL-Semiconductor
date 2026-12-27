import copy
import unittest

from gui_obligation_ledger import load, validate
from gui_acceptance_gate import coverage


class GuiObligationLedgerTest(unittest.TestCase):
    def test_source_inventory_is_provisional_and_not_executed(self):
        ledger = load()
        self.assertTrue(ledger["provisional"])
        self.assertIn("GUI-002", ledger["unreviewed"]["specIssues"])
        self.assertTrue(all("#/scenarios/" in o["sourceAnchor"] for o in ledger["obligations"]))
        result = coverage(ledger["obligations"], [], provisional=ledger["provisional"])
        self.assertEqual(result["passRate"], 0)

    def test_modified_expectation_and_duplicate_are_rejected(self):
        ledger = copy.deepcopy(load())
        ledger["obligations"][0]["expected"] = "PASS"
        ledger["obligations"].append(ledger["obligations"][0])
        errors = validate(ledger)
        self.assertTrue(any("duplicate" in error for error in errors))
        self.assertTrue(any("source expectations" in error for error in errors))
