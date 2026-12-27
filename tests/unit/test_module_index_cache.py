import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from module_index_cache import ModuleIndexCache
from source_index import IndexCancelled


class ModuleIndexCacheTest(unittest.TestCase):
    def test_weighted_eviction_and_oversized_result(self):
        cache = ModuleIndexCache(max_entries=3, max_nodes=5)
        a, b, c = (SimpleNamespace(nodes=[0] * n) for n in (2, 2, 3))
        cache["a"], cache["b"] = a, b
        self.assertIs(cache.get("a"), a)
        cache["c"] = c
        self.assertIsNone(cache.get("b"))
        self.assertIs(cache.get("a"), a)
        large = SimpleNamespace(nodes=[0] * 6)
        self.assertIs(cache.get_or_build("large", lambda: large), large)
        self.assertIsNone(cache.get("large"))

    def test_concurrent_build_is_shared(self):
        cache = ModuleIndexCache()
        entered, release = Event(), Event()
        result = SimpleNamespace(nodes=[1])
        calls = []

        def build():
            calls.append(1)
            entered.set()
            release.wait(5)
            return result

        with ThreadPoolExecutor(max_workers=4) as pool:
            first = pool.submit(cache.get_or_build, "module", build)
            self.assertTrue(entered.wait(5))
            others = [pool.submit(cache.get_or_build, "module", build) for _ in range(3)]
            release.set()
            self.assertTrue(all(f.result() is result for f in [first, *others]))
        self.assertEqual(len(calls), 1)

    def test_waiter_can_cancel_without_canceling_owner(self):
        cache = ModuleIndexCache()
        entered, release, cancel = Event(), Event(), Event()
        result = SimpleNamespace(nodes=[1])

        def build():
            entered.set()
            release.wait(5)
            return result

        with ThreadPoolExecutor(max_workers=2) as pool:
            owner = pool.submit(cache.get_or_build, "module", build)
            self.assertTrue(entered.wait(2))
            waiter = pool.submit(cache.get_or_build, "module", build, cancel)
            cancel.set()
            try:
                with self.assertRaises(IndexCancelled):
                    waiter.result(timeout=2)
            finally:
                release.set()
            self.assertIs(owner.result(timeout=2), result)

    def test_canceled_owner_does_not_publish(self):
        cache, cancel = ModuleIndexCache(), Event()

        def build():
            cancel.set()
            return SimpleNamespace(nodes=[1])

        with self.assertRaises(IndexCancelled):
            cache.get_or_build("module", build, cancel)
        self.assertIsNone(cache.get("module"))

    def test_active_waiter_retries_after_owner_cancellation(self):
        cache = ModuleIndexCache()
        entered, release = Event(), Event()
        result = SimpleNamespace(nodes=[1])

        def canceled_build():
            entered.set()
            release.wait(5)
            raise IndexCancelled("owner canceled")

        with ThreadPoolExecutor(max_workers=2) as pool:
            owner = pool.submit(cache.get_or_build, "module", canceled_build)
            self.assertTrue(entered.wait(2))
            shared = cache._builds["module"]
            waiting = Event()
            original_result = shared.result

            def wait_for_owner(*args, **kwargs):
                waiting.set()
                return original_result(*args, **kwargs)

            with patch.object(shared, "result", side_effect=wait_for_owner):
                waiter = pool.submit(cache.get_or_build, "module", lambda: result)
                self.assertTrue(waiting.wait(2))
                release.set()
                with self.assertRaises(IndexCancelled):
                    owner.result(timeout=2)
                self.assertIs(waiter.result(timeout=2), result)


if __name__ == "__main__":
    unittest.main()
