from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solver_reachability import run_task, validate_task

MODEL = dict(variables={'x': dict(type='Int', min=0, max=7)})
EXPRS = {'q1': 'x < 3', 'q2': 'x > 3', 'bad': 'x > 9', 'tgt': 'x == 2'}


def task(kind='gap', refs=('q1', 'q2'), **extra):
    base = dict(id='T1', kind=kind, snapshotId='s', profileId='p', modelDigest='m', assumptions=[],
                queryExprRef=list(refs), timeoutMs=2000, resourceLimit=10000, adapterVersion='a1')
    return dict(base, **extra)


def assume(state, ref='bad'):
    return dict(id='A1', exprRef=ref, origin='human', sourceAnchorRefs=['anc'], reviewState=state)


def run(t, **kw):
    return run_task(t, EXPRS, dict(m=MODEL, **kw))


class ContractTests(unittest.TestCase):
    def test_sat_result_has_all_fields_and_typed_witness(self):
        r = run(task())
        self.assertEqual((r['status'], r['taskId'], r['scope']), ('sat', 'T1', 'bounded'))
        self.assertEqual(r['witness'], [dict(variableId='x', type='Int', value=3, time=0)])
        for key in ('assumptionStatus', 'diagnostics', 'elapsedMs', 'inputDigest', 'solverVersion', 'proofArtifactRef'):
            self.assertIn(key, r)
        self.assertIsNone(r['proofArtifactRef'])
        self.assertFalse(r['independentlyChecked'])

    def test_unapproved_assumption_is_not_used_but_approved_one_is(self):
        r = run(task(assumptions=[assume('draft')]))
        self.assertEqual(r['status'], 'sat')
        self.assertIn('ASSUMPTION_UNAPPROVED', [d['code'] for d in r['diagnostics']])
        r = run(task(assumptions=[assume('approved')]))
        self.assertEqual((r['status'], r['assumptionStatus']), ('unsat', 'inconsistent'))

    def test_all_kinds_are_accepted_and_unknown_kind_is_an_error(self):
        for kind in ('satisfiability', 'overlap', 'gap', 'equivalence', 'inclusion', 'reachability', 'invariant_bounded'):
            extra = dict(transitionModelRef='tm', bound=1) if kind in ('reachability', 'invariant_bounded') else {}
            self.assertEqual(validate_task(task(kind, **extra)), [], kind)
        self.assertEqual(run(task('nonsense'))['status'], 'error')

    def test_invalid_tasks_are_errors(self):
        broken = task()
        del broken['snapshotId']
        self.assertEqual(run(broken)['status'], 'error')
        self.assertTrue(validate_task(task(assumptions=[dict(id='A')])))
        self.assertTrue(validate_task(task('reachability')))
        self.assertEqual(run_task(None, {}, {})['status'], 'error')

    def test_unresolved_refs_are_unknown_not_guessed(self):
        self.assertEqual(run(task(refs=('q1', 'missing')))['status'], 'unknown')
        self.assertEqual(run(task(assumptions=[assume('approved', 'nope')]))['status'], 'unknown')
        self.assertEqual(run_task(task(), EXPRS, {})['status'], 'unknown')

    def test_invariant_bounded_is_unsupported_and_cancel_is_honoured(self):
        r = run(task('invariant_bounded', transitionModelRef='tm', bound=2))
        self.assertEqual(r['status'], 'unsupported')
        r = run_task(task(), EXPRS, dict(m=MODEL), cancel=lambda: True)
        self.assertEqual(r['status'], 'canceled')

    def test_resource_limit_gives_timeout_never_unsat_and_scope_is_never_unbounded(self):
        t = task()
        t['resourceLimit'] = 2
        r = run(t)
        self.assertEqual(r['status'], 'timeout')
        self.assertNotEqual(r['scope'], 'unbounded')

    def test_digest_changes_with_task_and_unsat_is_not_independent_proof(self):
        a, b = run(task('overlap', ('q1', 'q1'))), run(task('overlap', ('q1', 'q2')))
        self.assertEqual((a['status'], b['status']), ('sat', 'unsat'))
        self.assertNotEqual(a['inputDigest'], b['inputDigest'])
        self.assertFalse(b['independentlyChecked'])

    def test_reachability_witness_has_time(self):
        tm = dict(states={'x': dict(type='Int', min=0, max=3)}, initial=['x == 0'],
                  transition=['(x == 0 && next_x == 1) || (x == 1 && next_x == 2) || (x == 2 && next_x == 3)'])
        t = task('reachability', ('tgt',), transitionModelRef='tm', bound=3)
        r = run_task(t, EXPRS, dict(m=MODEL, tm=tm))
        self.assertEqual(r['status'], 'sat')
        self.assertEqual([(w['time'], w['value']) for w in r['witness']], [(0, 0), (1, 1), (2, 2)])
        t['bound'] = 1
        self.assertEqual(run_task(t, EXPRS, dict(m=MODEL, tm=tm))['status'], 'unsat')

    def test_sol_d09_witness_stays_in_solver_lane_and_is_not_execution_evidence(self):
        for r in (run(task()), run(task('overlap', ('q1', 'q2'))), run(task(assumptions=[assume('approved')]))):
            self.assertEqual((r['lane'], r['executionEvidence']), ('solver', False))

    def test_sol_d07_unsupported_and_timeout_are_undecided_never_pass(self):
        t = task()
        t['resourceLimit'] = 2
        for r in (run(t), run(task('invariant_bounded', transitionModelRef='tm', bound=2))):
            self.assertIn(r['status'], ('timeout', 'unsupported'))
            self.assertIsNone(r['witness'])
            self.assertFalse(r['independentlyChecked'])


if __name__ == '__main__':
    unittest.main()
