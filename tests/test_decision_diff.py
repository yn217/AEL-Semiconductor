from itertools import product
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decision_diff import difference


class DecisionDiffTests(unittest.TestCase):
    def test_matches_explicit_coordinates(self):
        rng = random.Random(42)
        for _ in range(100):
            left = {str(i): rng.sample(list('abcd'), rng.randint(1, 4)) for i in range(4)}
            right = {str(i): rng.sample(list('abcd'), rng.randint(1, 4)) for i in range(4)}
            if rng.randrange(2):
                right.pop('0')
            def coords(dom):
                return [dict(zip(dom, values)) for values in product(*dom.values())]
            expected = [row for row in coords(left) if row not in coords(right)]
            result = difference(left, right, 7)
            self.assertEqual(result['count'], str(len(expected)))
            self.assertEqual(result['examples'], expected[:7])
            self.assertEqual(result['truncated'], len(expected) > 7)

    def test_skips_large_shared_blocks(self):
        left = {str(i): ['0', '1'] for i in range(80)}
        right = dict(left, **{'0': ['0']})
        result = difference(left, right, 2)
        self.assertEqual(result['count'], str(2 ** 79))
        self.assertEqual(len(result['examples']), 2)
        self.assertEqual(result['examples'][0]['0'], '1')
