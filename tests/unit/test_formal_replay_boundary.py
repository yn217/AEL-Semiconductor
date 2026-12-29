import unittest
from unittest.mock import patch

import formal_workbench as wb


class FormalReplayBoundaryTests(unittest.TestCase):
    def test_static_query_meaning_depends_on_property(self):
        for kind, sat, unsat in (
            ('EQUIVALENCE', 'MODEL_DIFFERENCE', 'EQUIVALENT_IN_MODEL'),
            ('GAP', 'UNCOVERED_CONDITION_CANDIDATE', 'NO_GAP_IN_MODEL'),
            ('IMPLICATION', 'MODEL_COUNTEREXAMPLE', 'IMPLICATION_HOLDS_IN_MODEL'),
            ('FORBIDDEN', 'FORBIDDEN_STATE_CANDIDATE', 'NO_FORBIDDEN_STATE_IN_MODEL'),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(wb.interpretation(kind, 'SAT'), sat)
                self.assertEqual(wb.interpretation(kind, 'UNSAT'), unsat)
                self.assertEqual(wb.interpretation(kind, 'UNKNOWN'), 'UNDECIDED')

    def test_bounded_reach_is_not_a_counterexample(self):
        self.assertEqual(wb.bounded_interpretation('STATE_REACH', 'SAT'), 'BOUNDED_TARGET_REACHED')
        self.assertEqual(wb.bounded_interpretation('STATE_REACH', 'UNSAT'), 'TARGET_NOT_REACHED_WITHIN_BOUND')
        self.assertEqual(wb.bounded_interpretation('INVARIANT', 'SAT'), 'MODEL_COUNTEREXAMPLE')
        self.assertEqual(wb.bounded_interpretation('INVARIANT', 'UNSAT'), 'NO_COUNTEREXAMPLE_WITHIN_BOUND')
        self.assertEqual(wb.bounded_interpretation('STATE_REACH', 'TIMEOUT'), 'UNDECIDED')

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
