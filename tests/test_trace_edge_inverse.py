import sys
import unittest
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex
from interval_index import IntervalIndex


class InverseTraceTest(unittest.TestCase):
    def test_large_source_index_does_not_block_other_windows(self):
        index = BrowseIndex.__new__(BrowseIndex)
        index.records = {"REQ": dict(kind="Requirement", sourceAnchors=[f"S-{i}" for i in range(400)])}
        def anchor(name, artifact, line):
            return dict(id=name, artifact=artifact, valid=True, snapshot=dict(span=dict(
                startLine=line, startColumn=1, endLine=line, endColumn=4)))
        index.anchors = {f"S-{i}": anchor(f"S-{i}", "SPEC", i + 1) for i in range(400)}
        index.anchors["D"] = anchor("D", "RTL", 1)
        index.impact_links = {"REQ": [dict(id="T", relation="implemented_by", reviewState="approved",
                                          anchors=[dict(anchorId="D")])]}
        index.trace_edge_cache = OrderedDict()
        index.impact_builds, index.impact_lock = {}, Lock()
        self.assertEqual(index.trace_edge_window("REQ", "RTL", 2, 2, "approved"), [])
        entered, release = Event(), Event()
        class GatedIndex(IntervalIndex):
            def __init__(self, rows):
                if len(rows) == 400:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError("source build gate")
                super().__init__(rows)
        with patch("browse.IntervalIndex", GatedIndex), ThreadPoolExecutor(2) as pool:
            building = pool.submit(index.trace_edge_window, "REQ", "RTL", 1, 1, "approved", "SPEC", 1, 1)
            try:
                self.assertTrue(entered.wait(5))
                other = pool.submit(index.trace_edge_window, "REQ", "RTL", 2, 2, "approved")
                self.assertEqual(other.result(timeout=2), [])
            finally:
                release.set()
            self.assertEqual(len(building.result(timeout=5)), 1)

    def test_dense_destination_seeks_sparse_source(self):
        index = BrowseIndex.__new__(BrowseIndex)
        index.records, index.anchors, index.impact_links = {}, {}, {}
        index.trace_edge_cache = OrderedDict()
        index.impact_builds, index.impact_lock = {}, Lock()
        index.parents = {"ROOT": []}

        def anchor(name, artifact, line):
            return dict(id=name, artifact=artifact, valid=True, snapshot=dict(span=dict(
                startLine=line, startColumn=1, endLine=line, endColumn=4)))

        for i in range(2000):
            owner, src, dst = f"REQ-{i}", f"S-{i}", f"D-{i}"
            index.parents["ROOT"].append(owner)
            index.records[owner] = dict(kind="Requirement", sourceAnchors=[src])
            index.anchors[src] = anchor(src, "SPEC", i + 1)
            index.anchors[dst] = anchor(dst, "RTL", 1)
            index.impact_links[owner] = [dict(id=f"T-{i}", relation="implemented_by",
                reviewState="approved", anchors=[dict(anchorId=dst)])]
        index.records["ROOT"] = dict(kind="Requirement", sourceAnchors=[])
        expected = index.trace_edge_window("ROOT", "RTL", 1, 1, "approved", "SPEC", 1999, 1999)
        self.assertEqual([(e["source"]["id"], e["dest"]["id"]) for e in expected], [("S-1998", "D-1998")])
        visits = []
        overlap = IntervalIndex.overlap

        def counted(tree, first, stop):
            for row in overlap(tree, first, stop):
                visits.append(row)
                yield row

        with patch.object(IntervalIndex, "overlap", counted):
            actual = index.trace_edge_window("ROOT", "RTL", 1, 1, "approved", "SPEC", 1999, 1999)
        self.assertEqual(actual, expected)
        self.assertLessEqual(len(visits), 2)
        index._cached_impact(("trace-edges", "ROOT"), dict)["inverseEdgeIndexes"].clear()
        entered, release = Event(), Event()

        class GatedIndex(IntervalIndex):
            def __init__(self, rows):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("index build gate")
                super().__init__(rows)

        with patch("browse.IntervalIndex", GatedIndex), ThreadPoolExecutor(2) as pool:
            building = pool.submit(index.trace_edge_window, "ROOT", "RTL", 1, 1, "approved", "SPEC", 1999, 1999)
            try:
                self.assertTrue(entered.wait(5))
                other = pool.submit(index.trace_edge_window, "ROOT", "RTL", 1, 1, "approved")
                self.assertEqual(len(other.result(timeout=2)), 9)
            finally:
                release.set()
            self.assertEqual(building.result(timeout=5), expected)

        index._cached_impact(("trace-edges", "ROOT"), dict)["edgeIndexes"].clear()
        entered.clear()
        release.clear()

        class GatedEdges(IntervalIndex):
            def __init__(self, rows):
                if rows:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError("edge build gate")
                super().__init__(rows)

        with patch("browse.IntervalIndex", GatedEdges), ThreadPoolExecutor(2) as pool:
            building = pool.submit(index.trace_edge_window, "ROOT", "RTL", 1, 1, "approved")
            try:
                self.assertTrue(entered.wait(5))
                other = pool.submit(index.trace_edge_window, "ROOT", "RTL", 1, 1, "proposed")
                self.assertEqual(other.result(timeout=2), [])
            finally:
                release.set()
            self.assertEqual(len(building.result(timeout=5)), 9)


if __name__ == "__main__":
    unittest.main()
