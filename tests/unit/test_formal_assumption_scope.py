import unittest

from sael.verification.formal_workbench import execute_static_batch, obligation_assumptions, sensitivity_plan


class FormalAssumptionScopeTest(unittest.TestCase):
    def test_scoped_obligations_do_not_share_contradictory_assumptions(self):
        x = dict(op='var', name='x')
        spec = dict(types={'x': {'kind': 'bool'}}, approximation='UNKNOWN',
                    assumptions=[dict(id='A', expression=x), dict(id='B', expression=dict(op='not', args=[x]))])
        obligations = [dict(kind='SAT', terms={'condition': x}, assumptionIds=['A']),
                       dict(kind='SAT', terms={'condition': x}, assumptionIds=['B']),
                       dict(kind='SAT', terms={'condition': x}, assumptionIds=[]),
                       dict(kind='SAT', terms={'condition': x})]
        results = execute_static_batch(spec, obligations)
        self.assertEqual([r['result'] for r in results], ['SAT', 'UNSAT', 'SAT', 'BLOCKED'])
        self.assertEqual([r['assumptionIds'] for r in results], [['A'], ['B'], [], ['A', 'B']])
        self.assertEqual(obligation_assumptions(spec, obligations[2]), [])

    def test_sensitivity_rejects_assumption_outside_obligation(self):
        spec = dict(assumptions=[dict(id='A'), dict(id='B')],
                    obligations=[dict(kind='SAT', assumptionIds=['A'])])
        with self.assertRaisesRegex(ValueError, 'unknown assumption'):
            sensitivity_plan(spec, 'scope', 'digest', 0, 'B')
