import random
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interval_index import IntervalIndex


class IntervalIndexTests(unittest.TestCase):
    def test_matches_linear_scan_with_exclusive_end(self):
        rng = random.Random(41)
        rows = []
        for i in range(3000):
            start = rng.randrange(1, 5000)
            rows.append(((start, 1), (start + rng.randrange(1, 200), 1), i))
        rows.sort()
        index = IntervalIndex(rows)
        for _ in range(200):
            first = (rng.randrange(1, 5200), 1)
            stop = (first[0] + rng.randrange(1, 100), 1)
            self.assertEqual(list(index.overlap(first, stop)),
                             [r for r in rows if r[0] < stop and r[1] > first])
        self.assertEqual(list(index.overlap((1, 1), (1, 1))), [])

    def test_long_interval_does_not_force_full_scan(self):
        class Counted(list):
            reads = 0

            def __getitem__(self, key):
                self.reads += 1
                return super().__getitem__(key)

        rows = Counted([((i + 1, 1), (1000000 if i == 0 else i + 2, 1), i)
                        for i in range(100000)])
        index = IntervalIndex(rows)
        rows.reads = 0
        self.assertEqual([r[2] for r in index.overlap((99999, 1), (100000, 1))], [0, 99998])
        self.assertLess(rows.reads, 200)
