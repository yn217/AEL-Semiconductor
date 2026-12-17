import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from module_index_cache import ModuleIndexCache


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


if __name__ == "__main__":
    unittest.main()
