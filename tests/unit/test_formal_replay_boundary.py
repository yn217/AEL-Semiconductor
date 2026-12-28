import unittest
from unittest.mock import patch

import formal_workbench as wb


class FormalReplayBoundaryTests(unittest.TestCase):
    def test_static_and_batch_do_not_interpret_mismatched_witness(self):
        spec = dict(types={'a': {'kind': 'bool'}}, assumptions=[], approximation='EXACT')
        obligation = dict(kind='SAT', terms=dict(condition=dict(op='var', name='a')))
        sat = dict(result='SAT', witness={'a': False})
        with patch.object(wb, 'solve', side_effect=[dict(result='SAT'), dict(sat)]), \
                patch.object(wb, 'replay', return_value='MISMATCH'):
            result = wb.execute(spec, obligation)
        self.assertEqual((result['result'], result['solverResult'], result['interpretation']),
                         ('ERROR', 'SAT', 'UNDECIDED'))
        with patch.object(wb, 'solve', return_value=dict(result='BATCH', items=[dict(result='SAT'), dict(sat)])), \
                patch.object(wb, 'replay', return_value='MISMATCH'):
            result = wb.execute_static_batch(spec, [obligation])[0]
        self.assertEqual((result['result'], result['interpretation']), ('ERROR', 'UNDECIDED'))

    def test_unknown_replay_preserves_raw_solver_status_without_conclusion(self):
        result = dict(result='SAT', replay='UNKNOWN', interpretation='MODEL_COUNTEREXAMPLE')
        wb.reconcile_replay(result)
        self.assertEqual((result['result'], result['solverResult'], result['interpretation']),
                         ('SAT', 'SAT', 'UNDECIDED'))

    def test_confirmed_replay_keeps_interpretation(self):
        result = dict(result='SAT', replay='CONFIRMED', interpretation='MODEL_COUNTEREXAMPLE')
        wb.reconcile_replay(result)
        self.assertEqual(result['interpretation'], 'MODEL_COUNTEREXAMPLE')

    def test_unconfirmed_witness_can_be_retried(self):
        spec = dict(obligations=[dict(id='O')], approximation='EXACT')
        plan = wb.retry_plan(spec, 'scope', 'model', 0, dict(result='SAT', replay='UNKNOWN'), 0)
        self.assertEqual(plan['previousResult'], 'SAT')
        with self.assertRaises(ValueError):
            wb.retry_plan(spec, 'scope', 'model', 0, dict(result='SAT', replay='CONFIRMED'), 0)


if __name__ == '__main__':
    unittest.main()
