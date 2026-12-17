import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import IndexCancelled, global_source_page


class GlobalSourceParallelTest(unittest.TestCase):
    def test_bounded_parallel_reads_preserve_catalog_order(self):
        lock = threading.Lock()
        active = peak = 0

        class Source:
            def __init__(self, index):
                self.index = index

            def search_page(self, term, line, column, cancel):
                nonlocal active, peak
                with lock:
                    active += 1
                    peak = max(peak, active)
                try:
                    time.sleep(.015 if self.index == 1 else .005)
                    if self.index == 3:
                        raise ValueError("later speculative failure")
                    return dict(items=[dict(line=1, column=1)] if self.index in (1, 2) else [], next=None)
                finally:
                    with lock:
                        active -= 1

        catalog = [dict(id=str(i)) for i in range(8)]
        sources = {str(i): Source(i) for i in range(8)}
        page = global_source_page(catalog, sources, "x")
        self.assertEqual(page["file"]["id"], "1")
        self.assertEqual(page["next"]["index"], 2)
        self.assertGreater(peak, 1)
        self.assertLessEqual(peak, 4)
        self.assertEqual(active, 0)

    def test_cancellation_and_cursor(self):
        calls = []

        class Source:
            def search_page(self, term, line, column, cancel):
                calls.append((line, column))
                if cancel.is_set():
                    raise IndexCancelled()
                return dict(items=[], next=dict(line=5, column=2) if line == 4 else None)

        catalog = [dict(id="a"), dict(id="b")]
        sources = dict(a=Source(), b=Source())
        canceled = threading.Event()
        canceled.set()
        with self.assertRaises(IndexCancelled):
            global_source_page(catalog, sources, "x", cancel=canceled)
        self.assertFalse(calls)
        page = global_source_page(catalog, sources, "x", line=4, column=3)
        self.assertEqual(page["next"], dict(index=0, position=dict(line=5, column=2)))
        self.assertIn((4, 3), calls)


if __name__ == "__main__":
    unittest.main()
