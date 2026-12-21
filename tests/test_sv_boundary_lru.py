import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sv_unit_cache import UnitBoundaryCache


class UnitCacheTests(unittest.TestCase):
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
