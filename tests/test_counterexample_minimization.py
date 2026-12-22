import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from counterexample_minimization import reduce_case, replay

V = json.loads((ROOT / 'tests/contracts/counterexample-minimization-vectors.json').read_text(encoding='utf-8'))


class MinimizationTests(unittest.TestCase):
    def test_all_vectors(self):
        refs = {r['id']: r for r in V['referenceResults']}
        for c in V['cases']:
            with self.subTest(c['id']):
                r = reduce_case(c)
                self.assertEqual((r['minimum'], r['best']), (c['minimum'], c['expected']))
                ref = refs[c['id']]
                self.assertEqual(r['attempts'], ref['attempts'])
                self.assertEqual(r.get('finalReplay'), ref.get('finalReplay'))

    def test_fifo_normal_and_abnormal_controls(self):
        c = dict(kind='fifo', seed=0)
        self.assertEqual(replay(c, 'WWWWWWWWB'), 'reproduced')
        self.assertEqual(replay(c, 'WWWWWWWB'), 'not_reproduced')
        self.assertEqual(replay(c, 'WX'), 'invalid')

    def test_budget_exhaustion_is_not_claimed_minimal(self):
        r = reduce_case(dict(V['cases'][0], budget=3))
        self.assertEqual(r['minimum'], 'best_found')
        self.assertLessEqual(r['attempts'], 3)

    def test_original_input_not_mutated(self):
        c = dict(V['cases'][0])
        before = dict(c)
        reduce_case(c)
        self.assertEqual(c, before)


if __name__ == '__main__':
    unittest.main()
