import sys
import unittest
from pathlib import Path
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import IndexCancelled
from task_router import _ordered_rtl_boundaries


class BoundarySortTests(unittest.TestCase):
    def test_order_across_modules(self):
        units = {"A": [(8, 9, 1, 1), (2, 3, 1, 1)],
                 "B": [(5, 6, 1, 1), (0, 1, 1, 1)]}
        self.assertEqual(list(_ordered_rtl_boundaries(units)),
                         [(0, 1), (2, 3), (5, 6), (8, 9)])

    def test_cancel_during_consumption(self):
        cancel = Event()
        units = {"A": [(i * 2, i * 2 + 1, 1, 1) for i in range(3000)]}
        boundaries = _ordered_rtl_boundaries(units, cancel)
        self.assertEqual(next(boundaries), (0, 1))
        cancel.set()
        with self.assertRaises(IndexCancelled):
            list(boundaries)

    def test_cancel_before_collection(self):
        cancel = Event()
        cancel.set()
        with self.assertRaises(IndexCancelled):
            list(_ordered_rtl_boundaries({"A": [(0, 1, 1, 1)]}, cancel))


if __name__ == "__main__":
    unittest.main()
