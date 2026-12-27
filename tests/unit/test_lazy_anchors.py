import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class LazyAnchorTest(unittest.TestCase):
    def test_compact_catalog_dense_anchor_pages_are_reused(self):
        anchors = [dict(id=f"ANC-{i:05}", kind="Anchor", valid=True, artifact="ART-ONE",
                        snapshot=dict(span=dict(startLine=2, startColumn=1, endLine=20, endColumn=1)))
                   for i in range(10000)]
        with patch("browse.LAZY_ANCHOR_LIMIT", 20000):
            index = BrowseIndex(anchors)
        self.assertEqual(index.anchor_page("ART-ONE", 19, 9998, 2),
                         dict(total=10000, items=["ANC-09998", "ANC-09999"]))
        class NoScan:
            def get(self, *args):
                raise AssertionError("paged navigation must reuse its index")
        index.small_anchors_by_artifact = NoScan()
        self.assertEqual(index.anchor_page("ART-ONE", 20), dict(total=0, items=[]))
        self.assertEqual(index.anchor_page("ART-ONE", 2, 50, 2),
                         dict(total=10000, items=["ANC-00050", "ANC-00051"]))

    def test_small_window_map_uses_precomputed_line_union(self):
        anchors = [dict(id=f"ANC-{i}", kind="Anchor", valid=True, artifact="ART-ONE",
                        snapshot=dict(span=dict(startLine=10, startColumn=1, endLine=12, endColumn=1)))
                   for i in range(10000)]
        with patch("browse.LAZY_ANCHOR_LIMIT", 20000):
            index = BrowseIndex(anchors)
        class NoScan:
            def get(self, *args):
                raise AssertionError("viewport queries must not scan anchors")
        index.small_anchors_by_artifact = NoScan()
        for _ in range(100):
            self.assertEqual(index.mapped_lines("ART-ONE", 9, 13), [10, 11])
            self.assertEqual(index.mapped_lines("ART-ONE", 12, 13), [])

    def test_exclusive_end_at_next_line_start(self):
        anchors = [dict(id="ANC-" + str(i), kind="Anchor", valid=True, artifact="ART-ONE",
                        snapshot=dict(span=dict(startLine=2, startColumn=3, endLine=4, endColumn=column)))
                   for i, column in enumerate((1, 2))]
        with patch("browse.LAZY_ANCHOR_LIMIT", 0):
            index = BrowseIndex(anchors)
        self.assertEqual(index.anchor_page("ART-ONE", 3)["total"], 2)
        self.assertEqual(index.anchor_page("ART-ONE", 4)["items"], ["ANC-1"])
        self.assertEqual(index.mapped_lines("ART-ONE", 4, 4), [4])
        anchors[1]["valid"] = False
        with patch("browse.LAZY_ANCHOR_LIMIT", 0):
            index = BrowseIndex(anchors)
        self.assertEqual(index.anchor_page("ART-ONE", 4)["total"], 0)
        self.assertEqual(index.mapped_lines("ART-ONE", 4, 4), [])

    def test_small_catalog_keeps_anchor_locations(self):
        anchor = dict(id="ANC-ONE", kind="Anchor", valid=True, artifact="ART-ONE",
                      snapshot=dict(span=dict(startLine=2, startColumn=1, endLine=3, endColumn=4)))
        with patch("browse.LAZY_ANCHOR_LIMIT", 1):
            index = BrowseIndex([anchor])
        self.assertFalse(index.lazy_anchors)
        self.assertEqual(index.catalog, [anchor])
        self.assertEqual(index.anchor_page("ART-ONE", 2), dict(items=["ANC-ONE"], total=1))
        self.assertEqual(index.anchor_page("ART-ONE", 4), dict(items=[], total=0))
        self.assertEqual(index.mapped_lines("ART-ONE", 1, 5), [2, 3])

    def test_small_and_large_line_queries_agree(self):
        anchors = [dict(id=f"ANC-{i}", kind="Anchor", valid=True, artifact="ART-ONE",
                        snapshot=dict(span=dict(startLine=i+1, startColumn=1,
                                                endLine=i+3, endColumn=1 if i % 2 else 2)))
                   for i in range(20)]
        with patch("browse.LAZY_ANCHOR_LIMIT", 100):
            small = BrowseIndex(anchors)
        with patch("browse.LAZY_ANCHOR_LIMIT", 0):
            large = BrowseIndex(anchors)
        for line in range(1, 25):
            self.assertEqual(small.anchor_page("ART-ONE", line, 2, 3),
                             large.anchor_page("ART-ONE", line, 2, 3))
            self.assertEqual(small.mapped_lines("ART-ONE", line, line),
                             large.mapped_lines("ART-ONE", line, line))

    def test_mapped_lines_and_pages_match_intervals(self):
        rng = random.Random(8)
        anchors = []
        for i in range(500):
            start = rng.randrange(1, 100)
            anchors.append(dict(id=f"ANC-{i:04}", kind="Anchor", valid=True, artifact="ART-ONE",
                snapshot=dict(span=dict(startLine=start, endLine=start + rng.randrange(30),
                                        startColumn=1, endColumn=3))))
        with patch("browse.LAZY_ANCHOR_LIMIT", 5):
            index = BrowseIndex(anchors)
        self.assertTrue(index.lazy_anchors)
        self.assertFalse(index.catalog)
        for line in range(1, 135):
            expected = sorted((a for a in anchors if a["snapshot"]["span"]["startLine"] <= line <=
                               a["snapshot"]["span"]["endLine"]),
                              key=lambda a: (a["snapshot"]["span"]["startLine"],
                                             a["snapshot"]["span"]["endLine"], a["id"]))
            page = index.anchor_page("ART-ONE", line, 13, 20)
            self.assertEqual(page["total"], len(expected))
            self.assertEqual(page["items"], [a["id"] for a in expected[13:33]])
            self.assertEqual(index.mapped_lines("ART-ONE", line, line), [line] if expected else [])
