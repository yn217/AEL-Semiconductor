import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from counterexample_minimization import compare_failure, reduce_case, replay

V = json.loads((ROOT / 'tests/contracts/counterexample-minimization-vectors.json').read_text(encoding='utf-8'))


class MinimizationTests(unittest.TestCase):
    def test_reduction_preserves_signature_and_root_reference(self):
        target = dict(obligationRef='O', checkpointRef='CP', checkerRef='CHK', instanceRef='u',
                      observableRef='ptr', violationKind='wrong_update', phase='post', cycle=3,
                      transactionRef='T', relativeCycle=1, rootCauseRef='R')
        shifted = dict(target, cycle=2)
        wrong = dict(target, rootCauseRef='other')
        self.assertEqual(compare_failure(shifted, target), 'different_failure')
        self.assertEqual(compare_failure(shifted, target, 'transaction_relative'), 'reproduced')
        self.assertEqual(compare_failure(wrong, target), 'different_failure')
        case = dict(kind='table', input='AB', targetFailure=target, budget=10,
                    outcomes={'AB': dict(status='reproduced', signature=target),
                              'A': dict(status='reproduced', signature=wrong),
                              'B': dict(status='reproduced')})
        result = reduce_case(case)
        self.assertEqual((result['best'], result['minimum']), ('AB', 'best_found'))
        fifo_target = dict(kind='fifo', seed=0, input='WWWWWWWWB', budget=5, targetFailure=target)
        self.assertEqual(replay(fifo_target, 'WWWWWWWWB'), 'unknown')
        self.assertEqual(reduce_case(fifo_target)['minimum'], 'unknown')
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

class InvalidReplayTest(unittest.TestCase):
    def test_invalid_replay_contract_is_rejected(self):
        for case in (dict(kind="other", input="W", budget=1),
                     dict(kind="fifo", input="W", budget=-1),
                     dict(kind="fifo", input=None, budget=1)):
            with self.assertRaises(ValueError):
                reduce_case(case)
