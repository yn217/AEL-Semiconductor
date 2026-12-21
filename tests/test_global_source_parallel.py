import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import IndexCancelled, global_source_page


class GlobalSourceParallelTest(unittest.TestCase):
    def test_cursor_pages_reuse_worker_pool(self):
        class Source:
            def search_page(self, term, line, column, cancel):
                return dict(items=[dict(line=line, column=column)],
                            next=dict(line=line+1, column=1))
        args = ([dict(id='a')], dict(a=Source()), 'x')
        with patch('source_index.ThreadPoolExecutor', side_effect=AssertionError('New worker pool')):
            first = global_source_page(*args)
            second = global_source_page(*args, **first['next']['position'])
        self.assertEqual(second['items'][0]['line'], 2)

    def test_catalog_admission_is_bounded_and_wait_is_cancelable(self):
        entered = threading.Event()
        release = threading.Event()
        canceled = threading.Event()
        lock = threading.Lock()
        count = 0

        class Source:
            def search_page(self, term, line, column, cancel):
                nonlocal count
                with lock:
                    count += 1
                    if count == 2:
                        entered.set()
                if not release.wait(5):
                    raise TimeoutError("test release")
                return dict(items=[], next=None)

        with patch("source_index._global_search_slots", threading.BoundedSemaphore(2)), ThreadPoolExecutor(3) as pool:
            args = ([dict(id="a")], dict(a=Source()), "x")
            first, second = pool.submit(global_source_page, *args), pool.submit(global_source_page, *args)
            try:
                self.assertTrue(entered.wait(3))
                third = pool.submit(global_source_page, *args, cancel=canceled)
                canceled.set()
                with self.assertRaises(IndexCancelled):
                    third.result(timeout=3)
                self.assertEqual(count, 2)
            finally:
                release.set()
            first.result(timeout=3)
            second.result(timeout=3)
            global_source_page(*args)
            self.assertEqual(count, 3)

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
                return dict(items=[], next=dict(line=line + 1, column=2))

        catalog = [dict(id="a"), dict(id="b")]
        sources = dict(a=Source(), b=Source())
        canceled = threading.Event()
        canceled.set()
        with self.assertRaises(IndexCancelled):
            global_source_page(catalog, sources, "x", cancel=canceled)
        self.assertFalse(calls)
        page = global_source_page(catalog, sources, "x", line=4, column=3)
        self.assertEqual(page["next"], dict(index=0, position=dict(line=12, column=2)))
        self.assertIn((4, 3), calls)

    def test_earlier_hit_does_not_wait_for_unrelated_speculative_io(self):
        started, release, finished = threading.Event(), threading.Event(), threading.Event()

        class Hit:
            def search_page(self, term, line, column, cancel):
                if not started.wait(3):
                    raise TimeoutError('speculative read did not start')
                return dict(items=[dict(line=1, column=1)], next=None)

        class Slow:
            def search_page(self, term, line, column, cancel):
                started.set()
                try:
                    release.wait(5)
                    self.canceled = cancel.is_set()
                    return dict(items=[], next=None)
                finally:
                    finished.set()

        slow = Slow()
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(global_source_page, [dict(id='a'), dict(id='b')],
                                 dict(a=Hit(), b=slow), 'x')
            try:
                self.assertTrue(started.wait(3))
                self.assertEqual(result.result(timeout=2)['file']['id'], 'a')
            finally:
                release.set()
            self.assertTrue(finished.wait(3))
            self.assertTrue(slow.canceled)

    def test_hit_after_empty_windows_and_resume(self):
        class Source:
            def search_page(self, term, line, column, cancel):
                if line == 11:
                    return dict(items=[dict(line=11, column=1)], next=None)
                return dict(items=[], next=dict(line=line + 1, column=1))

        catalog = [dict(id="a")]
        sources = dict(a=Source())
        first = global_source_page(catalog, sources, "x")
        self.assertEqual(first["next"]["position"]["line"], 9)
        second = global_source_page(catalog, sources, "x", index=0, **first["next"]["position"])
        self.assertEqual(second["items"][0]["line"], 11)


if __name__ == "__main__":
    unittest.main()
