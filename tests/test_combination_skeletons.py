from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from combination_skeletons import explore
from test_combination_catalog import fixture


class CombinationSkeletonTests(unittest.TestCase):
    def test_catalog_paging_and_scope_binding(self):
        model, entries, _, _ = fixture()
        first = explore(model, entries, "ordered_pair", ["OP-WR", "OP-RD"], size=2)
        self.assertEqual(first["total"], "4")
        self.assertEqual(first["rows"][0]["value"], ("OP-RD", "OP-RD"))
        self.assertFalse(first["evaluated"])
        second = explore(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], first["cursor"], 2)
        self.assertTrue(second["cursor"]["exhausted"])
        self.assertEqual(second["rows"][-1]["value"], ("OP-WR", "OP-WR"))
        for kind, operations in (("simultaneous_pair", ["OP-RD", "OP-WR"]),
                                 ("ordered_pair", ["OP-RD"])):
            with self.assertRaises(ValueError):
                explore(model, entries, kind, operations, first["cursor"])
        model.snapshot_id = "changed"
        with self.assertRaises(ValueError):
            explore(model, entries, "ordered_pair", ["OP-RD", "OP-WR"], first["cursor"])

    def test_invalid_catalog_and_selection_are_rejected(self):
        model, entries, _, _ = fixture()
        for operations in ([], ["OP-RD", "OP-RD"], ["UNKNOWN"]):
            with self.assertRaises(ValueError):
                explore(model, entries, "simultaneous_pair", operations)
        with self.assertRaises(ValueError):
            explore(model, entries + [entries[0]], "simultaneous_pair", ["OP-RD"])
        with self.assertRaises(ValueError):
            explore(model, entries, "simultaneous_pair", ["OP-RD"], [])
