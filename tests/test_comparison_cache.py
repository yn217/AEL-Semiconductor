from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Event, Lock
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from comparison_cache import ComparisonCache


class ComparisonCacheTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
