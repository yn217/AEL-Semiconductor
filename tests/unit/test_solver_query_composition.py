import unittest

from solver_reachability import run_task, validate_task


def task(kind, refs, **extra):
    return dict(id='T', kind=kind, snapshotId='S', profileId='P', modelDigest='M',
                queryExprRef=refs, assumptions=[], timeoutMs=2000, resourceLimit=100,
                adapterVersion='1', **extra)


MODEL = dict(variables={'x': dict(type='Int', min=0, max=7)}, domain=[])


class QueryCompositionTests(unittest.TestCase):
    def test_empty_gap_is_satisfiable_only_in_nonempty_legal_region(self):
        t = task('gap', [])
        self.assertEqual(validate_task(t), [])
        result = run_task(t, {}, {'M': MODEL})
        self.assertEqual((result['status'], result['assumptionStatus']), ('sat', 'consistent'))
        empty = dict(MODEL, domain=['x < 0'])
        result = run_task(t, {}, {'M': empty})
        self.assertEqual((result['status'], result['assumptionStatus']), ('unsat', 'inconsistent'))
        self.assertTrue(validate_task(task('overlap', [])))

    def test_expectations_require_same_observation_type_and_time(self):
        expected = [dict(observation='out', type='Bool', time=0, value=True),
                    dict(observation='out', type='Bool', time=0, value=False)]
        t = task('expectation_conflict', ['a', 'b'], expectations=expected)
        exprs = dict(a='x < 4', b='x > 2')
        result = run_task(t, exprs, {'M': MODEL})
        self.assertEqual(result['status'], 'sat')
        self.assertEqual(result['witness'][0]['value'], 3)
        changed = [expected[0], dict(expected[1], time=1)]
        result = run_task(dict(t, expectations=changed), exprs, {'M': MODEL})
        self.assertEqual(result['status'], 'unknown')
        self.assertIn('NO_COMPARABLE_EXPECTATIONS', [d['code'] for d in result['diagnostics']])
        self.assertTrue(validate_task(dict(t, expectations=[])))
