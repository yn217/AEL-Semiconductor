import unittest

from sael.verification.formal_workbench import audit_plan, execute_static_batch, obligation_assumptions, sensitivity_plan


class FormalAssumptionScopeTest(unittest.TestCase):
    def test_bounded_execution_with_removed_assumption(self):
        from sael.verification.formal_workbench import execute, mark_what_if
        true = dict(op='lit', type={'kind': 'bool'}, value=True)
        false = dict(op='lit', type={'kind': 'bool'}, value=False)
        spec = dict(types={'s': {'kind': 'bool'}}, approximation='UNKNOWN',
                    assumptions=[dict(id='A', expression=false)])
        obligation = dict(kind='INVARIANT', mode='BMC', bound=2, state=['s'],
                          initial=true, transition=true, bad=true, checkScope='FINAL')
        self.assertEqual(execute(spec, obligation)['result'], 'BLOCKED')
        result = mark_what_if(execute(dict(spec, assumptions=[]), obligation))
        self.assertEqual(result['result'], 'SAT')
        self.assertEqual(result['modelReview'], 'WHAT_IF_UNAPPROVED')
        self.assertEqual(result['applicability']['usage'], 'WHAT_IF_UNAPPROVED')

    def test_bounded_sensitivity_preserves_scope_and_rejects_replay(self):
        spec = dict(assumptions=[dict(id='A')], obligations=[
            dict(kind='INVARIANT', mode='BMC', bound=8, checkScope='FINAL', assumptionIds=['A']),
            dict(kind='REPLAY', assumptionIds=['A'])])
        plan = sensitivity_plan(spec, 'scope', 'digest', 0, 'A')
        self.assertEqual((plan['obligation']['bound'], plan['obligation']['checkScope']), (8, 'FINAL'))
        with self.assertRaisesRegex(ValueError, 'replay'):
            sensitivity_plan(spec, 'scope', 'digest', 1, 'A')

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

    def test_audit_preview_binds_selected_assumptions_and_index(self):
        spec = dict(approximation='EXACT', assumptions=[dict(id='A'), dict(id='B')],
                    obligations=[dict(assumptionIds=['A']), dict(assumptionIds=[])])
        global_plan = audit_plan(spec, 'scope', 'digest')
        selected = audit_plan(spec, 'scope', 'digest', 0)
        empty = audit_plan(spec, 'scope', 'digest', 1)
        self.assertEqual([a['id'] for a in selected['assumptions']], ['A'])
        self.assertEqual(empty['assumptions'], [])
        self.assertEqual(len({p['previewDigest'] for p in (global_plan, selected, empty)}), 3)
        with self.assertRaises(ValueError):
            audit_plan(spec, 'scope', 'digest', 2)
