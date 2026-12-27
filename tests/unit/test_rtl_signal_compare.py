import unittest
from types import SimpleNamespace
from unittest.mock import patch

from rtl_reverse_inventory import Inventory


class SignalCompareTest(unittest.TestCase):
    def test_exact_module_write_and_paging(self):
        inventory = Inventory.__new__(Inventory)
        inventory.module = "fifo"
        inventory.level = "L1-selective"
        inventory.trace_index = None
        rows = [dict(symbol="fifo.empty", span=dict(startLine=n, startColumn=1,
                     endLine=n, endColumn=5)) for n in (10, 20)]
        inventory.by_module = {("empty", "write", "fifo"): tuple(enumerate(rows)),
                               ("empty", "write", "other"): ((0, rows[0]),)}
        model = SimpleNamespace(records={})
        page = inventory.signal_page(model, "empty", 0, 1)
        self.assertEqual((page["total"], page["next"]), (2, 1))
        self.assertEqual(page["items"][0]["span"]["startLine"], 10)
        self.assertEqual(inventory.signal_page(model, "missing")["total"], 0)
        with self.assertRaises(ValueError):
            inventory.signal_page(model, "empty", -1)

    @patch("rtl_reverse_inventory.reviews.describe", return_value={"reviewState": "proposed"})
    @patch("rtl_reverse_inventory.overlaps", return_value=(["TR-1"], False))
    def test_registered_link_is_not_a_semantic_verdict(self, _overlaps, _describe):
        inventory = Inventory.__new__(Inventory)
        inventory.module, inventory.level, inventory.trace_index = "fifo", "L1", None
        inventory.by_module = {("x", "write", "fifo"): ((0, dict(symbol="fifo.x", span={})),)}
        model = SimpleNamespace(records={"TR-1": {"from": {"id": "REQ-1"}},
                                         "REQ-1": {"id": "REQ-1", "statement": "expected"}})
        page = inventory.signal_page(model, "x")
        link = page["items"][0]["links"][0]
        self.assertEqual((link["requirementId"], link["statement"]), ("REQ-1", "expected"))
        self.assertNotIn("semanticState", link)
