import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from expected_set import IdSet, plain_bitmap_bytes


def rnd(rng):
    return {rng.randrange(300) for _ in range(rng.randrange(200))}


class IdSetTests(unittest.TestCase):
    def test_oracle_random(self):
        rng = random.Random(633)
        for _ in range(300):
            a, b = rnd(rng), rnd(rng)
            A, _ = IdSet.from_ids(a)
            B, _ = IdSet.from_ids(b)
            self.assertEqual(len(A), len(a))
            for x in range(310):
                self.assertEqual(x in A, x in a)
            for got, want in ((A.union(B), a | b), (A.intersection(B), a & b), (A.difference(B), a - b)):
                self.assertEqual(got.page(0, 10**6)[0], sorted(want))
                self.assertEqual(len(got), len(want))

    def test_306m_obligations_exact(self):
        total = 3_060_000
        expected = IdSet([(0, total)])
        done = IdSet([(0, 1_000_000), (2_000_000, 2_500_000)])
        t = time.perf_counter()
        remaining = expected.difference(done)
        self.assertEqual(len(remaining), total - 1_500_000)
        self.assertEqual(remaining.page(0, 3)[0], [1_000_000, 1_000_001, 1_000_002])
        self.assertEqual(remaining.page(2_499_999, 2)[0], [2_500_000, 2_500_001])
        self.assertLess(time.perf_counter() - t, 5)
        self.assertEqual(plain_bitmap_bytes(total), 382_500)
        self.assertEqual(len(remaining.runs), 2)
        self.assertNotIn(1_999_999 + 1, remaining)
        self.assertIn(2_500_000, remaining)

    def test_duplicates_reported_before_collapse(self):
        s, dups = IdSet.from_ids([1, 2, 2, 3, 1])
        self.assertEqual(dups, [2, 1])
        self.assertEqual(s.runs, ((1, 4),))

    def test_sorted_stream_matches_unsorted_and_rejects_invalid_order(self):
        ids = [0, 0, 1, 2, 9, 10, 10, 40]
        streamed, duplicates = IdSet.from_sorted_ids(iter(ids))
        reference, expected_duplicates = IdSet.from_ids(ids)
        self.assertEqual(streamed.runs, reference.runs)
        self.assertEqual(streamed.digest(), reference.digest())
        self.assertEqual(duplicates, expected_duplicates)
        for invalid in ([1, 0], [True], [-1], [1, '2']):
            with self.assertRaises(ValueError):
                IdSet.from_sorted_ids(iter(invalid))

    def test_page_cursor_resumes_without_loss(self):
        s = IdSet([(0, 3), (10, 14)])
        got, cur = [], 0
        while cur is not None:
            ids, cur = s.page(cur, 2)
            got += ids
        self.assertEqual(got, [0, 1, 2, 10, 11, 12, 13])

    def test_fragmented_difference_and_late_cursor(self):
        a = IdSet((i * 4, i * 4 + 2) for i in range(20000))
        b = IdSet((i * 4 + 1, i * 4 + 3) for i in range(20000))
        remaining = a.difference(b)
        self.assertEqual(len(remaining), 20000)
        self.assertEqual(remaining.page(79990, 2), ([79992, 79996], None))

    def test_digest_canonical(self):
        self.assertEqual(IdSet([(0, 2), (2, 5)]).digest(), IdSet([(0, 5)]).digest())
        self.assertNotEqual(IdSet([(0, 5)]).digest(), IdSet([(0, 4)]).digest())

    def test_invalid(self):
        for bad in ([(-1, 2)], [(3, 1)], [("a", 2)]):
            with self.assertRaises(ValueError):
                IdSet(bad)
        with self.assertRaises(ValueError):
            IdSet().page(0, 0)


if __name__ == "__main__":
    unittest.main()
