import random
from array import array
from threading import Event
import time
from unittest.mock import patch
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex, SelectionBuildError


class SelectionRangesTest(unittest.TestCase):
    def test_collect_streams_sparse_and_dense_matches(self):
        rows = [dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                     snapshot=dict(span=dict(startLine=1, startColumn=2, endLine=1, endColumn=7)))
                for i in range(1100)]
        for count in (20, 1100):
            index = BrowseIndex(rows[:count], force_lazy_anchors=True)
            seen = []
            index.selection_page("RTL", 1, 3, 1, 6, collect=seen.append)
            self.assertEqual(len(seen), count)
            self.assertEqual(set(seen), {row["id"] for row in rows[:count]})

    def test_sparse_lazy_selection_reuses_line_index(self):
        rows = [dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                     snapshot=dict(span=dict(startLine=i * 10 + 1, startColumn=2,
                                             endLine=i * 10 + 1, endColumn=7)))
                for i in range(3000)]
        index = BrowseIndex(rows, force_lazy_anchors=True)
        coords = (15001, 3, 15001, 6)
        self.assertEqual(index.warm_selection("RTL", coords), "ready")
        page = index.selection_page("RTL", *coords)
        self.assertEqual(page["items"], [dict(id="A-1500", start=(15001, 2),
                                              end=(15001, 7), match="contains")])
        self.assertNotIn("RTL", index.selection_indexes)
        self.assertEqual(index.selection_page("RTL", 15001, 7, 15001, 8)["total"], 0)
        self.assertEqual(index.selection_page("RTL", 15000, 1, 15001, 1)["total"], 0)

    def test_dense_lazy_selection_reuses_line_index(self):
        rows = [dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                     snapshot=dict(span=dict(startLine=1, startColumn=2, endLine=1, endColumn=7)))
                for i in range(1025)]
        index = BrowseIndex(rows, force_lazy_anchors=True)
        self.assertEqual(index.warm_selection("RTL", (1, 3, 1, 6)), "ready")
        page = index.selection_page("RTL", 1, 3, 1, 6, size=3)
        self.assertEqual(page["total"], 1025)
        self.assertEqual(len(page["items"]), 3)
        self.assertNotIn("RTL", index.selection_indexes)
        reference = BrowseIndex(rows)
        for offset in (0, 1020, 2000):
            self.assertEqual(index.selection_page("RTL", 1, 3, 1, 6, offset, 3),
                             reference.selection_page("RTL", 1, 3, 1, 6, offset, 3))

    def test_very_broad_selection_keeps_background_index_path(self):
        rows = [dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                     snapshot=dict(span=dict(startLine=1, startColumn=2, endLine=1, endColumn=7)))
                for i in range(17000)]
        index = BrowseIndex(rows, force_lazy_anchors=True)
        self.assertIsNone(index._indexed_selection_window("RTL", 1, 1, 8))
        page = index.selection_page("RTL", 1, 1, 1, 8, size=3)
        self.assertEqual(page["total"], len(rows))
        self.assertIn("RTL", index.selection_indexes)

    def test_dense_pages_and_reverse_share_bounded_matches(self):
        rows = [dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                     snapshot=dict(span=dict(startLine=1, startColumn=2, endLine=1, endColumn=200)))
                for i in range(1100)]
        index = BrowseIndex(rows, force_lazy_anchors=True)
        first = index.selection_page("RTL", 1, 3, 1, 190, size=5)
        original = index.anchor_indexes["RTL"]
        class NoScan(list):
            def __getitem__(self, key):
                raise AssertionError("cached selection rescanned anchors")
        index.anchor_indexes["RTL"] = (NoScan(original[0]), *original[1:])
        second = index.selection_page("RTL", 1, 3, 1, 190, start=5, size=5)
        self.assertEqual(first["total"], second["total"])
        self.assertNotEqual(first["items"], second["items"])
        self.assertEqual(index.reverse_selection("RTL", 1, 3, 1, 190)["total"], 0)
        index.anchor_indexes["RTL"] = original
        for column in range(4, 75):
            index.selection_page("RTL", 1, column, 1, 190, size=1)
        self.assertLessEqual(len(index.selection_matches), 64)
        self.assertLessEqual(index.selection_match_weight, 32768)

    def test_sparse_matches_full_index_for_multiline_ranges(self):
        rng = random.Random(71)
        rows = []
        for i in range(600):
            line = rng.randrange(1, 100)
            column = rng.randrange(1, 20)
            end_line = line + rng.randrange(0, 4)
            end_column = rng.randrange(column + 1, 30) if end_line == line else rng.randrange(1, 30)
            rows.append(dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                snapshot=dict(span=dict(startLine=line, startColumn=column,
                                        endLine=end_line, endColumn=end_column))))
        sparse, full = BrowseIndex(rows, force_lazy_anchors=True), BrowseIndex(rows)
        for _ in range(40):
            line = rng.randrange(1, 100)
            coords = (line, 3, line + rng.randrange(0, 3), 15)
            self.assertEqual(sparse.selection_page("RTL", *coords, 2, 17),
                             full.selection_page("RTL", *coords, 2, 17))
        self.assertNotIn("RTL", sparse.selection_indexes)

    def test_unindexed_artifact_does_not_scan_global_anchors(self):
        anchor = dict(id="A", kind="Anchor", artifact="RTL", valid=True,
                      snapshot=dict(span=dict(startLine=1, startColumn=2, endLine=1, endColumn=4)))
        with patch("browse.LAZY_ANCHOR_LIMIT", 0):
            index = BrowseIndex([anchor])
        class NoGlobalScan(dict):
            def values(self):
                raise AssertionError("unexpected global anchor scan")
        index.anchors = NoGlobalScan(index.anchors)
        self.assertEqual(index.warm_selection("OTHER"), "ready")
        self.assertEqual(index.selection_page("OTHER", 1, 1, 1, 5), dict(items=[], total=0))
        self.assertEqual(index.selection_page("RTL", 1, 1, 1, 5)["total"], 1)

    def test_small_catalog_selection_uses_artifact_partition(self):
        anchors = [dict(id=f"A-{i}", kind="Anchor", artifact=f"RTL-{i}", valid=True,
                        snapshot=dict(span=dict(startLine=1, startColumn=2, endLine=1, endColumn=4)))
                   for i in range(100)]
        index = BrowseIndex(anchors)
        class NoGlobalScan(dict):
            def values(self):
                raise AssertionError("unexpected global anchor scan")
        index.anchors = NoGlobalScan(index.anchors)
        self.assertEqual(index.selection_page("RTL-42", 1, 1, 1, 5)["items"][0]["id"], "A-42")
        self.assertEqual(index.selection_page("UNKNOWN", 1, 1, 1, 5)["total"], 0)

    def test_half_open_overlap_and_paging(self):
        rng = random.Random(42)
        rows = []
        for i in range(500):
            a = (rng.randrange(1, 20), rng.randrange(1, 50))
            b = (a[0] + rng.randrange(1, 4), rng.randrange(1, 50))
            rows.append(dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                snapshot=dict(span=dict(startLine=a[0], startColumn=a[1], endLine=b[0], endColumn=b[1]))))
        index = BrowseIndex(rows)
        for begin, end in [((5, 20), (5, 30)), ((3, 1), (12, 15)), ((22, 1), (23, 1))]:
            expected = []
            for row in rows:
                s = row["snapshot"]["span"]
                a, b = (s["startLine"], s["startColumn"]), (s["endLine"], s["endColumn"])
                if a < end and b > begin:
                    expected.append((a, b, row["id"]))
            expected.sort()
            actual = []
            for start in range(0, len(expected), 17):
                page = index.selection_page("RTL", *begin, *end, start, 17)
                self.assertEqual(page["total"], len(expected))
                actual.extend(item["id"] for item in page["items"])
            self.assertEqual(actual, [key for _, _, key in expected])
        with self.assertRaises(ValueError):
            index.selection_page("RTL", 3, 5, 3, 5)

    def test_match_categories_and_touching_boundaries(self):
        spans = [(2, 3), (1, 5), (3, 4), (1, 3), (4, 6)]
        rows = [dict(id=f"A-{i}", kind="Anchor", artifact="RTL", valid=True,
                     snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=a, endColumn=b)))
                for i, (a, b) in enumerate(spans)]
        page = BrowseIndex(rows).selection_page("RTL", 1, 2, 1, 4)
        self.assertEqual({item["id"]: item["match"] for item in page["items"]},
                         {"A-0": "contained", "A-1": "contains", "A-2": "contained", "A-3": "overlap"})
        exact = BrowseIndex(rows).selection_page("RTL", 1, 2, 1, 3)["items"]
        self.assertEqual(next(item["match"] for item in exact if item["id"] == "A-0"), "exact")

    def test_compact_index_and_wide_coordinates(self):
        for line, compact in [(1_000_000, True), (2**65, False)]:
            anchor = dict(id="A", kind="Anchor", artifact="RTL", valid=True,
                          snapshot=dict(span=dict(startLine=line, startColumn=2, endLine=line, endColumn=7)))
            index = BrowseIndex([anchor])
            page = index.selection_page("RTL", line, 3, line, 6)
            self.assertEqual(page["items"][0]["match"], "contains")
            self.assertEqual(page["items"][0]["start"], (line, 2))
            self.assertEqual(isinstance(index.selection_indexes["RTL"][4], array), compact)

    def test_warm_build_is_shared_and_nonblocking(self):
        index = BrowseIndex([])
        entered, release = Event(), Event()
        build = index.selection_page
        def blocked(*args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return build(*args)
        with patch.object(index, "selection_page", side_effect=blocked) as mock:
            self.assertEqual(index.warm_selection("RTL"), "building")
            self.assertTrue(entered.wait(5))
            self.assertEqual(index.warm_selection("RTL"), "building")
            release.set()
            deadline = time.monotonic() + 5
            while index.warm_selection("RTL") != "ready" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(index.warm_selection("RTL"), "ready")
            self.assertEqual(mock.call_count, 1)

    def test_failed_warm_build_can_retry(self):
        index = BrowseIndex([])
        entered, release = Event(), Event()
        def fail(*args):
            entered.set()
            release.wait(5)
            raise ValueError("broken")
        with patch.object(index, "selection_page", side_effect=fail):
            self.assertEqual(index.warm_selection("RTL"), "building")
            self.assertTrue(entered.wait(5))
            job = index.selection_jobs["RTL"]
            release.set()
            with self.assertRaises(ValueError):
                job.result(timeout=5)
            with self.assertRaises(SelectionBuildError):
                index.warm_selection("RTL")
        self.assertIn(index.warm_selection("RTL"), ("building", "ready"))
