"""Focused correctness and work bounds for source-to-trace lookup."""
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api_read import View
from interval_index import IntervalIndex


class CountedRows(list):
    reads = 0

    def __getitem__(self, key):
        self.reads += 1
        return super().__getitem__(key)


class TraceIntervalLookupTests(unittest.TestCase):
    def view(self, rows):
        view = View.__new__(View)
        view.interval_indexes = {'A': IntervalIndex(rows)}
        view.by_anchor = {aid: [aid] for _, _, aid in rows}
        return view

    def test_matches_sorted_scan_at_boundaries_and_overlaps(self):
        rng = random.Random(45)
        rows = sorted(((n, 1), (n + rng.randrange(5), 5), str(n)) for n in range(1, 300))
        view = self.view(rows)
        for line in range(1, 305):
            start, end = (line, 3), (line, 5)
            expected = [aid for first, last, aid in rows if first <= end and last > start]
            self.assertEqual(list(view._at('A', start, end)), expected)
        self.assertEqual(list(view._at('missing', (1, 1), (1, 1))), [])

    def test_long_anchor_does_not_force_scan_of_unrelated_anchors(self):
        rows = CountedRows([((1, 1), (100_000, 1), 'long')] +
                           [((n, 1), (n, 2), str(n)) for n in range(2, 30_000)])
        view = self.view(rows)
        rows.reads = 0
        self.assertEqual(list(view._at('A', (29_999, 1), (29_999, 1))), ['long', '29999'])
        self.assertLess(rows.reads, 100)


if __name__ == '__main__':
    unittest.main()
