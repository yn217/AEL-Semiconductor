from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Event, Lock
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from comparison_cache import ComparisonCache
from source_index import IndexCancelled


class ComparisonCacheTest(unittest.TestCase):
    def test_canceled_owner_does_not_cancel_other_reader(self):
        cache = ComparisonCache()
        entered, release, cancel = Event(), Event(), Event()

        def build():
            entered.set()
            self.assertTrue(release.wait(5))
            return "old"

        with ThreadPoolExecutor(2) as pool:
            owner = pool.submit(cache.get, "shared", build, cancel=cancel)
            self.assertTrue(entered.wait(5))
            reader = pool.submit(cache.get, "shared", lambda: "rebuilt")
            cancel.set()
            release.set()
            with self.assertRaises(IndexCancelled):
                owner.result(5)
            self.assertEqual(reader.result(5), "rebuilt")
        self.assertEqual(cache.get("shared", lambda: self.fail("cache miss")), "rebuilt")

    def test_canceled_reader_does_not_stop_owner(self):
        cache = ComparisonCache()
        entered, release, cancel = Event(), Event(), Event()

        def build():
            entered.set()
            self.assertTrue(release.wait(5))
            return "result"

        with ThreadPoolExecutor(2) as pool:
            owner = pool.submit(cache.get, "shared", build)
            self.assertTrue(entered.wait(5))
            reader = pool.submit(cache.get, "shared", lambda: "unexpected", cancel=cancel)
            cancel.set()
            try:
                with self.assertRaises(IndexCancelled):
                    reader.result(5)
            finally:
                release.set()
            self.assertEqual(owner.result(5), "result")

    def test_independent_keys_and_shared_build(self):
        cache = ComparisonCache()
        entered, release = Event(), Event()
        calls, lock = [], Lock()

        def slow():
            with lock:
                calls.append(1)
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return ("slow",)

        with ThreadPoolExecutor(3) as pool:
            first = pool.submit(cache.get, "slow", slow)
            self.assertTrue(entered.wait(5))
            second = pool.submit(cache.get, "slow", slow)
            try:
                self.assertEqual(pool.submit(cache.get, "fast", lambda: "fast").result(2), "fast")
            finally:
                release.set()
            self.assertEqual(first.result(5), second.result(5))
        self.assertEqual(len(calls), 1)

    def test_failure_retry_and_lru(self):
        cache = ComparisonCache(capacity=2)
        def fail():
            raise ValueError("invalid source")
        with self.assertRaises(ValueError):
            cache.get("a", fail)
        self.assertEqual(cache.get("a", lambda: 1), 1)
        cache.get("b", lambda: 2)
        cache.get("a", fail)
        cache.get("c", lambda: 3)
        self.assertEqual(cache.get("b", lambda: 4), 4)

    def test_byte_budget_evicts_and_does_not_retain_oversized_results(self):
        from comparison_cache import result_size
        size = result_size("x" * 100, 1000)
        cache = ComparisonCache(capacity=4, max_bytes=size * 2)
        cache.get("a", lambda: "a" * 100)
        cache.get("b", lambda: "b" * 100)
        cache.get("a", lambda: self.fail("cache miss"))
        cache.get("c", lambda: "c" * 100)
        self.assertEqual(cache.get("b", lambda: "rebuilt"), "rebuilt")
        self.assertEqual(cache.get("large", lambda: "x" * 1000), "x" * 1000)
        self.assertEqual(cache.get("large", lambda: "rebuilt"), "rebuilt")
        self.assertLessEqual(cache._bytes, cache._max_bytes)

    def test_large_comparison_pages_reuse_temporary_storage(self):
        from comparison_cache import PagedResults
        cache = ComparisonCache(max_bytes=8192)
        rows = [{"id": str(i), "text": "信号" * 100} for i in range(100)]
        first, scope = cache.get_paged("rtl", lambda: (rows, "file"), with_scope=True)
        self.assertIsInstance(first, PagedResults)
        self.assertEqual(scope, "file")
        second, _ = cache.get_paged("rtl", lambda: self.fail("recomputed"), with_scope=True)
        self.assertIs(first, second)
        self.assertEqual(second[90:100], rows[90:100])
        self.assertEqual(second[-1], rows[-1])
        with self.assertRaises(IndexError):
            second[100]

    def test_contiguous_pages_use_one_read_and_preserve_slice_order(self):
        from comparison_cache import PagedResults
        rows = [{"id": i, "text": "信号"} for i in range(250)]
        pages = PagedResults(rows, 1024 * 1024)
        pages._file = Mock(wraps=pages._file)
        self.assertEqual(pages[100:200], rows[100:200])
        self.assertEqual(pages._file.read.call_count, 1)
        self.assertEqual(pages[8:2:-2], rows[8:2:-2])
        self.assertEqual(pages[200:100], [])

    def test_cancel_stops_spooling_large_comparison(self):
        from comparison_cache import PagedResults
        cancel = Event()
        consumed = []

        def rows():
            for i in range(10000):
                consumed.append(i)
                if i == 5:
                    cancel.set()
                yield {"id": i}

        with self.assertRaises(IndexCancelled):
            PagedResults(rows(), 1024 * 1024, cancel=cancel)
        self.assertLessEqual(len(consumed), 257)


if __name__ == "__main__":
    unittest.main()
