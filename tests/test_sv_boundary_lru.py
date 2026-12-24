import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sv_unit_cache import UnitBoundaryCache, DerivedUnitCache


class UnitCacheTests(unittest.TestCase):
    def test_derived_cache_returns_oversized_values_without_retaining_them(self):
        cache = DerivedUnitCache(max_files=2, max_units=3)
        cache["a"] = (1, 2)
        cache["b"] = (3,)
        self.assertEqual(cache.get("a"), (1, 2))
        cache["c"] = (4,)
        self.assertNotIn("b", cache)
        large = (1, 2, 3, 4)
        self.assertIs(cache.setdefault("large", large), large)
        self.assertNotIn("large", cache)
        self.assertEqual(dict(cache), {"a": (1, 2), "c": (4,)})

    def test_lru_weight_replacement_and_oversized_entries(self):
        cache = UnitBoundaryCache(max_files=2, max_units=4)
        cache["a"] = {"m": [1, 2]}
        cache["b"] = {"m": [3]}
        self.assertEqual(cache.get("a"), {"m": [1, 2]})
        cache["c"] = {"m": [4, 5]}
        self.assertNotIn("b", cache)
        self.assertEqual(cache.units, 4)
        cache["a"] = {"m": [1] * 5}
        self.assertNotIn("a", cache)
        self.assertEqual(cache.units, 2)
        cache.clear()
        self.assertEqual((len(cache), cache.units), (0, 0))

    def test_empty_files_count_toward_limit(self):
        cache = UnitBoundaryCache(max_files=2, max_units=2)
        for key in "abc":
            cache[key] = {}
        self.assertEqual(list(cache), ["b", "c"])
        self.assertEqual(cache.units, 2)


if __name__ == "__main__":
    unittest.main()
