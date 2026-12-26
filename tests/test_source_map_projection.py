import unittest

from source_map_projection import page
from test_source_coverage_ledger import scope, entry, unit


class SourceMapProjectionTest(unittest.TestCase):
    def test_snapshot_paging_and_independent_states(self):
        s = scope(units=[unit("P1")], entries=[entry("E1"), entry("E2", disp="NO_REQUIREMENT",
                  reason="reviewed", sourcePosition="p1", review="APPROVED")])
        s["storeVersion"] = 1
        s["generation"] = 1
        first = page(s, limit=1)
        self.assertEqual(len(first["layers"]), 12)
        self.assertEqual(first["nextOffset"], 1)
        second = page(s, first["mapSnapshotId"], offset=1)
        self.assertEqual(second["items"][0]["layers"]["L05"], "NO_REQUIREMENT")
        s["storeVersion"] = 2
        with self.assertRaises(ValueError):
            page(s, first["mapSnapshotId"])
