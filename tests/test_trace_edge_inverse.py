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
    def test_explicit_anchor_uses_reverse_links_and_preserves_owner_scope(self):
        def anchor(name, artifact):
            return dict(id=name, artifact=artifact, valid=True, snapshot=dict(span=dict(
                startLine=1, startColumn=1, endLine=1, endColumn=4)))

        def trace(name, owner, state):
            return dict(id=name, relation="implemented_by", reviewState=state,
                        **{"from": {"id": owner}}, anchors=[dict(anchorId="D")])

        index = BrowseIndex.__new__(BrowseIndex)
        index.records = {
            "ROOT": dict(kind="Requirement", sourceAnchors=["S"]),
            "CHILD": dict(kind="Requirement", parent="ROOT", sourceAnchors=["C"]),
            "OTHER": dict(kind="Requirement", sourceAnchors=["O"]),
            "T1": trace("T1", "ROOT", "approved"),
            "T2": trace("T2", "CHILD", "approved"),
            "T3": trace("T3", "OTHER", "approved"),
            "T4": trace("T4", "ROOT", "proposed"),
        }
        index.anchors = {name: anchor(name, "RTL" if name == "D" else "SPEC")
                         for name in ("D", "S", "C", "O")}
        index.traces_by_anchor = {"D": ["T1", "T2", "T3", "T4"]}
        index.trace_edge_cache = OrderedDict()
        index.impact_builds, index.impact_lock = {}, Lock()
        direct = index.trace_edge_window("ROOT", "RTL", 1, 1, "approved",
                                         direct_only=True, only_anchor="D")
        self.assertEqual([edge["trace"] for edge in direct], ["T1"])
        subtree = index.trace_edge_window("ROOT", "RTL", 1, 1, "approved", only_anchor="D")
        self.assertEqual({edge["trace"] for edge in subtree}, {"T1", "T2"})
        proposed = index.trace_edge_window("ROOT", "RTL", 1, 1, "proposed",
                                           direct_only=True, only_anchor="D")
        self.assertEqual([edge["trace"] for edge in proposed], ["T4"])
        self.assertEqual(index.trace_edge_window("ROOT", "RTL", 1, 1, "approved",
                                                 only_anchor="MISSING"), [])

    def test_hot_artifact_indexes_survive_cache_churn(self):
        index = BrowseIndex.__new__(BrowseIndex)
        def anchor(name, artifact):
            return dict(id=name, artifact=artifact, valid=True, snapshot=dict(span=dict(
                startLine=1, startColumn=1, endLine=1, endColumn=4)))
        ids = [f'S-{i}' for i in range(257)]
        index.records = {'REQ': dict(kind='Requirement', sourceAnchors=ids)}
        index.anchors = {name: anchor(name, 'SPEC') for name in ids}
        index.anchors['D'] = anchor('D', 'RTL')
        index.impact_links = {'REQ': [dict(id='T', relation='implemented_by',
            reviewState='approved', anchors=[dict(anchorId='D')])]}
        index.trace_edge_cache = OrderedDict()
        index.impact_builds, index.impact_lock = {}, Lock()
        for i in range(8):
            index.trace_edge_window('REQ', f'RTL-{i}', 1, 1, 'approved')
        index.trace_edge_window('REQ', 'RTL-0', 1, 1, 'approved')
        index.trace_edge_window('REQ', 'RTL-8', 1, 1, 'approved')
        cache = index._cached_impact(('trace-edges', 'REQ'), dict)
        self.assertIn(('RTL-0', 'approved', False), cache['edgeIndexes'])
        self.assertNotIn(('RTL-1', 'approved', False), cache['edgeIndexes'])
        for i in range(32):
            index.trace_edge_window('REQ', 'RTL', 1, 1, 'approved', f'SPEC-{i}', 1, 1)
        index.trace_edge_window('REQ', 'RTL', 1, 1, 'approved', 'SPEC-0', 1, 1)
        index.trace_edge_window('REQ', 'RTL', 1, 1, 'approved', 'SPEC-32', 1, 1)
        self.assertIn(('REQ', 'SPEC-0'), cache['sourceEdgeIndexes'])
        self.assertNotIn(('REQ', 'SPEC-1'), cache['sourceEdgeIndexes'])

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
