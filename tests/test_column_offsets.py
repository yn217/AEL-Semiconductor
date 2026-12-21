from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import ColumnOffsets


class ColumnOffsetTests(unittest.TestCase):
    def test_predecessors_survive_updates_and_lru_eviction(self):
        cache = ColumnOffsets()
        oracle = {}
        rng = random.Random(42)
        for _ in range(3000):
            key = rng.randrange(12), rng.randrange(1, 30)
            value = rng.randrange(100000)
            cache[key] = value
            cache.move_to_end(key)
            oracle.pop(key, None)
            oracle[key] = value
            if len(oracle) > 128:
                oldest = next(iter(oracle))
                self.assertEqual(cache.popitem(last=False), (oldest, oracle.pop(oldest)))
            line, column = rng.randrange(12), rng.randrange(1, 35)
            candidates = [(c, v) for (ln, c), v in oracle.items() if ln == line and c <= column]
            self.assertEqual(cache.predecessor(line, column), max(candidates, default=None))
        cache.clear()
        self.assertIsNone(cache.predecessor(1, 30))
        self.assertFalse(cache.columns)


if __name__ == "__main__":
    unittest.main()
