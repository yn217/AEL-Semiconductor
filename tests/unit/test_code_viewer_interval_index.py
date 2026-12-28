import random
from types import SimpleNamespace
import unittest

from sael.server.code_viewer_view import _end_tree, _overlapping_indices, anchor_window


class IntervalIndexTest(unittest.TestCase):
    def test_matches_scan_with_overlaps_and_versions(self):
        rng = random.Random(24)
        rows = [dict(startLine=i, endLine=i + rng.randrange(80), version='h' if i % 3 else 'old')
                for i in range(1, 1001)]
        tree = _end_tree(rows)
        model = SimpleNamespace(_code_view_anchor_index={'A': (rows, list(range(1, 1001)), tree)})
        for first in range(1, 1001, 31):
            last = first + 10
            expected = [r for r in rows if r['startLine'] <= last and r['endLine'] >= first and r['version'] == 'h']
            self.assertEqual(anchor_window(model, 'A', 'h', first, last), expected)

    def test_long_anchor_does_not_force_scanning_expired_anchors(self):
        rows = [dict(endLine=i) for i in range(1, 10001)]
        rows[0]['endLine'] = 10001

        class CountedTree(list):
            reads = 0

            def __getitem__(self, index):
                self.reads += 1
                return super().__getitem__(index)

        tree = CountedTree(_end_tree(rows))
        self.assertEqual(list(_overlapping_indices(tree, len(rows), 10000)), [0, 9999])
        self.assertLess(tree.reads, 100)
