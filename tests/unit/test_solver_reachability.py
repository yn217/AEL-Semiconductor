from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from bounded_solver import solve, reach, SOLVER_VERSION
import solver_reachability as sr
from solver_reachability import run_task, validate_task
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_bounded_solver import chain, task as bs_task

MODEL = dict(variables={'x': dict(type='Int', min=0, max=7)}, domain=[])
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
    def test_witness_rejects_undefined_path_contract_and_wrong_length(self):
        model = dict(states={'x': dict(type='Int', min=0, max=1)}, inputs={}, bound=2,
                     initial=['x == 0'], transition=['next_x == 1'], target='x == 1')
        result = dict(kind='reachability', scope='bounded', status='sat', length=1,
                      witness=[dict(x=0), dict(x=1)])
        self.assertEqual(sr.validate_witness(model, result)['status'], 'sat')
        for bad_model, bad_result in ((dict(model, initial=[]), result),
                                      (dict(model, transition=[]), result),
                                      (model, dict(result, length=0)),
                                      (model, dict(result, scope='unbounded'))):
            checked = sr.validate_witness(bad_model, bad_result)
            self.assertEqual((checked['status'], checked['witness']), ('error', None))

    def test_task_query_arity_and_bound_are_checked_before_resolution(self):
        self.assertFalse(validate_task(task('gap', [])))
        self.assertFalse(validate_task(task('equivalence', ['q1', 'q2'])))
        self.assertTrue(validate_task(task('satisfiability', ['q1', 'q2'])))
        self.assertTrue(validate_task(task('overlap', ['q1'])))
        self.assertTrue(validate_task(task('reachability', ['q1'], transitionModelRef='M', bound=65)))

    def test_worker_input_error_and_partial_invalidation(self):
        result = sr.run_cancellable('solve', dict(id='bad', kind='invalid'))
        self.assertEqual((result['status'], result['diagnostics'][0]['code']), ('error', 'WORKER_INPUT_ERROR'))
        with self.assertRaises(ValueError):
            sr.run_cancellable('other', {})
        cache = sr.ReachabilityCache(max_entries=1)
        t = dict(bs_task('gap', ['x < 3']), snapshotId='S', profileId='P')
        cache.save_partial(t, dict(status='canceled'))
        cache.invalidate(snapshot_id='S')
        self.assertEqual(cache.partials, {})

    def test_overlap_witness_requires_any_pair_not_all_rules(self):
        r = run_task(task('overlap', refs=('q1', 'q1b', 'q2')),
                     dict(EXPRS, q1b='x == 1'), dict(m=MODEL))
        self.assertEqual(r['status'], 'sat')
        self.assertEqual(r['witness'][0]['value'], 1)

    def test_malformed_references_and_duplicate_assumptions_are_errors(self):
        for broken in (task(queryExprRef=[{}]), task(modelDigest={}),
                       task(assumptions=[assume('approved'), assume('draft')]),
                       task(assumptions=[dict(assume('approved'), sourceAnchorRefs='anchor')])):
            self.assertTrue(validate_task(broken))
            self.assertEqual(run(broken)['status'], 'error')

    def test_sat_result_has_all_fields_and_typed_witness(self):
        r = run(task())
        self.assertEqual((r['status'], r['taskId'], r['scope']), ('sat', 'T1', 'condition_only'))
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

    def test_scope_is_preserved_on_early_exits(self):
        self.assertEqual(run_task(task(), EXPRS, {})['scope'], 'condition_only')
        self.assertEqual(run_task(task(), EXPRS, dict(m=MODEL), cancel=lambda: True)['scope'], 'condition_only')
        t = task('reachability', transitionModelRef='tm', bound=0)
        self.assertEqual(run_task(t, EXPRS, {})['scope'], 'bounded')

    def test_digest_changes_with_task_and_unsat_is_not_independent_proof(self):
        a, b = run(task('overlap', ('q1', 'q1'))), run(task('overlap', ('q1', 'q2')))
        self.assertEqual((a['status'], b['status']), ('sat', 'unsat'))
        self.assertNotEqual(a['inputDigest'], b['inputDigest'])
        self.assertFalse(b['independentlyChecked'])

    def test_reachability_witness_has_time(self):
        tm = dict(states={'x': dict(type='Int', min=0, max=3)}, inputs={}, initial=['x == 0'], domainRef='clk_main',
                  transition=['(x == 0 && next_x == 1) || (x == 1 && next_x == 2) || (x == 2 && next_x == 3)'],
                  assumptionRefs=[], sourceLayer='spec', snapshotId='s', profileId='p')
        t = task('reachability', ('tgt',), transitionModelRef='tm', bound=3)
        r = run_task(t, EXPRS, dict(m=MODEL, tm=tm))
        self.assertEqual(r['status'], 'sat')
        self.assertEqual([(w['time'], w['value']) for w in r['witness']], [(0, 0), (1, 1), (2, 2)])
        t['bound'] = 1
        self.assertEqual(run_task(t, EXPRS, dict(m=MODEL, tm=tm))['status'], 'unsat')

    def test_reachability_with_several_queries_is_unknown_not_silently_truncated(self):
        tm = dict(states={'x': dict(type='Int', min=0, max=3)}, initial=['x == 0'],
                  transition=['(x == 0 && next_x == 1) || (x == 1 && next_x == 2) || (x == 2 && next_x == 3)'])
        t = task('reachability', ('tgt', 'bad'), transitionModelRef='tm', bound=3)
        r = run_task(t, EXPRS, dict(m=MODEL, tm=tm))
        self.assertEqual(r['status'], 'error')
        self.assertIsNone(r['witness'])
        self.assertTrue(any(d['code'] == 'INVALID_TASK' for d in r['diagnostics']))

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


def keyed(t, **extra):
    return dict(t, snapshotId='S1', profileId='P1', **extra)


SLOW = dict(id='L', kind='satisfiability', maxAssignments=10 ** 12, timeoutMs=60000,
            variables={'a': dict(type='Bits', width=16), 'b': dict(type='Bits', width=16)}, queries=['false'])


class WitnessTests(unittest.TestCase):
    def test_reach_witness_becomes_labelled_time_series_in_separate_lane(self):
        m = chain(3)
        table = sr.witness_table(m, reach(m))
        self.assertEqual((table['lane'], table['origin'], table['simulated'], table['evidence']),
                         ('solver_witness', 'solver', False, False))
        self.assertEqual([r['n'] for r in table['rows']], [0, 1, 2, 3])
        self.assertEqual([r['time'] for r in table['rows']], [0, 1, 2, 3])

    def test_solve_witness_and_no_witness(self):
        t = bs_task('gap', ['x < 3', 'x > 3'])
        self.assertEqual(sr.witness_table(t, solve(t))['rows'], [dict(time=0, x=3)])
        u = bs_task('overlap', ['x < 4', 'x >= 4'])
        self.assertIsNone(sr.witness_table(u, solve(u)))

    def test_valid_witness_passes_and_tampered_becomes_error(self):
        t = bs_task('gap', ['x < 3', 'x > 3'])
        r = solve(t)
        self.assertEqual(sr.validate_witness(t, r)['status'], 'sat')
        for bad in (dict(x=2), dict(x=99), dict(x=True), {}):
            got = sr.validate_witness(t, dict(r, witness=bad))
            self.assertEqual(got['status'], 'error', bad)
            self.assertIn('WITNESS_MODEL_MISMATCH', [d['code'] for d in got['diagnostics']])

    def test_tampered_reach_path_is_error(self):
        m = chain(3)
        r = reach(m)
        self.assertEqual(sr.validate_witness(m, r)['status'], 'sat')
        for path in ([dict(n=0), dict(n=2), dict(n=3)], [dict(n=1), dict(n=2), dict(n=3)],
                     [dict(n=0), dict(n=1)], []):
            self.assertEqual(sr.validate_witness(m, dict(r, witness=path))['status'], 'error', path)

    def test_assumption_violation_in_witness_is_error(self):
        t = bs_task('satisfiability', ['x < 8'], assumptions=[dict(id='A', expr='x > 5', reviewState='approved')])
        r = solve(t)
        self.assertEqual(sr.validate_witness(t, r)['status'], 'sat')
        self.assertEqual(sr.validate_witness(t, dict(r, witness=dict(x=1)))['status'], 'error')


class CacheTests(unittest.TestCase):
    def test_key_has_all_components_and_changes_with_each(self):
        base = keyed(bs_task('gap', ['x < 3', 'x > 3']), bound=2,
                     assumptions=[dict(id='A', expr='x < 7', reviewState='approved')])
        key = sr.cache_key(base)
        self.assertEqual(len(key), 8)
        variants = [dict(base, snapshotId='S2'), dict(base, profileId='P2'), dict(base, modelDigest='m'),
                    dict(base, assumptions=[dict(id='A', expr='x < 6', reviewState='approved')]),
                    dict(base, queries=['x < 3', 'x > 4']), dict(base, bound=3)]
        for v in variants:
            self.assertNotEqual(sr.cache_key(v), key)
        self.assertNotEqual(sr.cache_key(base, 'enum-2'), key)
        with self.assertRaises(ValueError):
            sr.cache_key(bs_task('gap', ['x < 3']))

    def test_hit_miss_and_isolation(self):
        cache, t = sr.ReachabilityCache(), keyed(bs_task('gap', ['x < 3', 'x > 3']))
        self.assertIsNone(cache.get(t))
        self.assertTrue(cache.put(t, solve(t)))
        self.assertEqual(cache.get(t)['status'], 'sat')
        self.assertIsNone(cache.get(dict(t, snapshotId='S2')))
        self.assertIsNone(cache.get(dict(t, profileId='P2')))
        self.assertEqual(cache.invalidate('S1'), 1)

    def test_timeout_unknown_error_canceled_are_never_cached(self):
        cache = sr.ReachabilityCache()
        t = keyed(bs_task('overlap', ['x < 4', 'x >= 4'], maxAssignments=2))
        r = solve(t)
        self.assertEqual(r['status'], 'timeout')
        for status in ('timeout', 'unknown', 'error', 'canceled', 'unsupported'):
            self.assertFalse(cache.put(t, dict(r, status=status)))
        self.assertIsNone(cache.get(t))
        self.assertTrue(cache.put(t, dict(r, status='unsat')))

    def test_other_solver_version_not_stored(self):
        cache, t = sr.ReachabilityCache(), keyed(bs_task('gap', ['x < 3', 'x > 3']))
        self.assertFalse(cache.put(t, dict(solve(t), solverVersion='other')))


TM_SPEC = dict(stateRefs={'x': dict(type='Int', min=0, max=3)}, inputRefs={}, initialPredicate=['x == 0'],
               transitionPredicate=['(x == 0 && next_x == 1) || (x == 1 && next_x == 2)'],
               domainRef='clk_main', assumptionRefs=['A1'], sourceLayer='spec', snapshotId='s', profileId='p')


def reach_task(**extra):
    base = task('reachability', ('tgt',), transitionModelRef='tm', bound=3, assumptions=[assume('approved', 'q1')])
    return dict(base, **extra)


class TransitionModelTests(unittest.TestCase):
    def test_seven_spec_fields_map_to_engine_fields_and_pass_through(self):
        self.assertEqual(set(sr.TRANSITION_MODEL_FIELDS), {'stateRefs', 'inputRefs', 'initialPredicate',
                         'transitionPredicate', 'domainRef', 'assumptionRefs', 'sourceLayer'})
        model, problems = sr.normalize_transition_model(TM_SPEC)
        self.assertEqual(problems, [])
        self.assertEqual((model['states'], model['initial']), (TM_SPEC['stateRefs'], ['x == 0']))
        r = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual(r['status'], 'sat')
        self.assertEqual([w['time'] for w in r['witness']], [0, 1, 2])

    def test_engine_names_still_work(self):
        tm = dict(states=TM_SPEC['stateRefs'], inputs={}, initial=['x == 0'], domainRef='clk_main',
                  transition=TM_SPEC['transitionPredicate'], assumptionRefs=['A1'], sourceLayer='spec',
                  snapshotId='s', profileId='p')
        self.assertEqual(run_task(reach_task(), EXPRS, dict(tm=tm))['status'], 'sat')

    def test_missing_contract_field_is_unknown_not_decided(self):
        for field in ('inputRefs', 'assumptionRefs', 'sourceLayer'):
            tm = {k: v for k, v in TM_SPEC.items() if k != field}
            r = run_task(reach_task(), EXPRS, dict(tm=tm))
            self.assertEqual((r['status'], r['witness']), ('unknown', None), field)
            self.assertIn(dict(code='MODEL_FIELD_MISSING', field=field.replace('inputRefs', 'inputs')),
                          r['diagnostics'])

    def test_missing_domain_ref_in_cancellable_run_is_unknown(self):
        model, _ = sr.normalize_transition_model({k: v for k, v in TM_SPEC.items() if k != 'domainRef'})
        payload = dict(model, id='T', bound=3, target='x == 2')
        r = sr.run_cancellable('reach', payload)
        self.assertEqual((r['status'], r['witness']), ('unknown', None))
        self.assertIn('DOMAIN_UNDEFINED', [d['code'] for d in r['diagnostics']])

    def test_malformed_fields_and_double_naming_are_errors(self):
        for bad in (dict(TM_SPEC, stateRefs=['x']), dict(TM_SPEC, initialPredicate='x == 0'),
                    dict(TM_SPEC, transitionPredicate=[1]), dict(TM_SPEC, domainRef=''),
                    dict(TM_SPEC, sourceLayer=3), dict(TM_SPEC, assumptionRefs='A1'),
                    dict(TM_SPEC, states=TM_SPEC['stateRefs'])):
            r = run_task(reach_task(), EXPRS, dict(tm=bad))
            self.assertEqual(r['status'], 'error', bad)
            self.assertEqual(r['diagnostics'][-1]['code'], 'INVALID_TRANSITION_MODEL')
        self.assertEqual(sr.normalize_transition_model([])[1], ['transition model must be an object'])

    def test_undefined_initial_or_transition_does_not_start_and_is_not_completed(self):
        no_init = {k: v for k, v in TM_SPEC.items() if k != 'initialPredicate'}
        r = run_task(reach_task(), EXPRS, dict(tm=no_init))
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('INITIAL_STATE_UNDEFINED', [d['code'] for d in r['diagnostics']])
        no_trans = {k: v for k, v in TM_SPEC.items() if k != 'transitionPredicate'}
        r = run_task(reach_task(), EXPRS, dict(tm=no_trans))
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('TRANSITION_UNDEFINED', [d['code'] for d in r['diagnostics']])

    def test_multiple_domains_are_unsupported(self):
        r = run_task(reach_task(), EXPRS, dict(tm=dict(TM_SPEC, domainRef=['a', 'b'])))
        self.assertNotEqual(r['status'], 'sat')

    def test_domain_and_source_layer_reach_the_engine_result(self):
        model, _ = sr.normalize_transition_model(TM_SPEC)
        raw = reach(dict(model, id='T', bound=3, target='x == 2'))
        self.assertEqual((raw['domainRef'], raw['sourceLayer'], raw['assumptionRefs']),
                         ('clk_main', 'spec', ['A1']))


class ReachabilityVersionProfileTests(unittest.TestCase):
    def test_snapshot_profile_and_adapter_change_digest_and_cache_key(self):
        base = reach_task()
        run_ = lambda t: run_task(t, EXPRS, dict(tm=TM_SPEC))
        for variant in (dict(base, snapshotId='s2'), dict(base, profileId='p2'), dict(base, adapterVersion='a2')):
            self.assertNotEqual(run_(variant)['inputDigest'], run_(base)['inputDigest'])
        keyed_ = lambda t: dict(t, states=TM_SPEC['stateRefs'], initial=['x == 0'], target='x == 2')
        key = sr.cache_key(keyed_(base))
        self.assertNotEqual(sr.cache_key(keyed_(dict(base, snapshotId='s2'))), key)
        self.assertNotEqual(sr.cache_key(keyed_(dict(base, profileId='p2'))), key)
        self.assertNotEqual(sr.cache_key(keyed_(dict(base, bound=2))), key)

    def test_cache_isolated_by_profile_and_rejects_other_solver_version(self):
        cache, t = sr.ReachabilityCache(), reach_task()
        result = run_task(t, EXPRS, dict(tm=TM_SPEC))
        keys = dict(input_digest=result['inputDigest'], resolved=result['reproduction']['resolved'])
        self.assertTrue(cache.put(t, result, **keys))
        self.assertIsNone(cache.get(dict(t, profileId='p2'), **keys))
        self.assertIsNone(cache.get(dict(t, snapshotId='s2'), **keys))
        self.assertFalse(cache.put(t, dict(result, solverVersion='other'), **keys))
        self.assertEqual(cache.invalidate(profile_id='p'), 1)

    def test_reachability_view_reports_bound_and_never_allows_exclusion(self):
        view = sr.run_reachability(dict(reach_task(), bound=1), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual(view['status'], 'bounded_no_witness')
        self.assertEqual((view['exploredDepth'], view['exclusionAllowed'], view['closureComplete']), (1, False, False))


class ExclusionTests(unittest.TestCase):
    def test_unreachable_is_review_required_candidate_only(self):
        m = chain(2)
        c = sr.exclusion_candidate(m, reach(m))
        self.assertEqual((c['requiresHumanReview'], c['excluded'], c['reviewState'], c['scope']),
                         (True, False, 'pending', 'bounded'))
        self.assertIsNone(sr.exclusion_candidate(chain(3), reach(chain(3))))
        self.assertIsNone(sr.exclusion_candidate(m, dict(reach(m), status='unknown')))
        self.assertIsNone(sr.exclusion_candidate(m, dict(reach(m), status='timeout')))


class RunTaskIntegrationTests(unittest.TestCase):
    def _patched(self, name, witness):
        import bounded_solver
        original = getattr(bounded_solver, name)
        setattr(bounded_solver, name, lambda p, cancel=None: dict(original(p), witness=witness))
        self.addCleanup(setattr, bounded_solver, name, original)

    def test_valid_results_pass_validation_for_every_engine_kind(self):
        for kind, refs, status in (('satisfiability', ('q1',), 'sat'), ('gap', ('q1', 'q2'), 'sat'),
                                   ('overlap', ('q1', 'q1'), 'sat'), ('inclusion', ('q1', 'q2'), 'sat'),
                                   ('equivalence', ('q1', 'q2'), 'sat')):
            r = run(task(kind, refs))
            self.assertEqual(r['status'], status, kind)
            self.assertNotIn('WITNESS_MODEL_MISMATCH', [d['code'] for d in r['diagnostics']], kind)
        self.assertEqual(run(task())['kind'], 'gap')

    def test_tampered_solve_witness_through_run_task_is_error(self):
        for bad in (dict(x=3, y=1), dict(x=99), dict(x=2), {}):
            self._patched('solve', bad)
            r = run(task())
            self.assertEqual(r['status'], 'error', bad)
            self.assertIsNone(r['witness'])
            self.assertIn('WITNESS_MODEL_MISMATCH', [d['code'] for d in r['diagnostics']])

    def test_tampered_reach_path_through_run_task_is_error(self):
        self._patched('reach', [dict(x=0), dict(x=3)])
        r = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual(r['status'], 'error')
        self.assertIsNone(r['witness'])
        self.assertIn('WITNESS_MODEL_MISMATCH', [d['code'] for d in r['diagnostics']])

    def test_unsat_reachability_result_yields_pending_exclusion_candidate(self):
        r = run_task(dict(reach_task(), bound=1), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual(r['status'], 'unsat')
        c = sr.exclusion_candidate(None, r)
        self.assertEqual((c['requiresHumanReview'], c['excluded'], c['reviewState'], c['bound']),
                         (True, False, 'pending', 1))
        self.assertIsNone(sr.exclusion_candidate(None, run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))))

    def test_validate_witness_without_kind_in_result_does_not_false_error(self):
        t = bs_task('gap', ['x < 3', 'x > 3'])
        r = solve(t)
        r.pop('kind', None)
        self.assertEqual(sr.validate_witness(t, r)['status'], 'sat')


class WorkerTests(unittest.TestCase):
    def test_completes_normally(self):
        got = sr.run_cancellable('solve', bs_task('gap', ['x < 3', 'x > 3']))
        self.assertEqual((got['status'], got['witness']), ('sat', dict(x=3)))

    def test_cancel_stops_worker_and_saves_partial(self):
        slow = keyed(SLOW)
        cache, flag = sr.ReachabilityCache(), threading.Event()
        threading.Timer(1.5, flag.set).start()
        started = time.monotonic()
        got = sr.run_cancellable('solve', slow, cancel=flag.is_set, cache=cache)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((got['status'], got['partial'], got['workerStopped']), ('canceled', True, True))
        self.assertIsNone(got['witness'])
        self.assertEqual(len(cache.partials), 1)
        self.assertIsNone(cache.get(slow))

    def test_hard_timeout_is_not_unsat(self):
        got = sr.run_cancellable('solve', SLOW, hard_timeout_s=1.0)
        self.assertEqual((got['status'], got['workerStopped']), ('timeout', True))


class InputDigestAndCancelTests(unittest.TestCase):
    def test_input_digest_follows_resolved_query_text(self):
        a = run_task(task('satisfiability', ('q1',)), dict(EXPRS, q1='x == 1'), dict(m=MODEL))
        b = run_task(task('satisfiability', ('q1',)), dict(EXPRS, q1='x > 9'), dict(m=MODEL))
        self.assertEqual((a['status'], b['status']), ('sat', 'unsat'))
        self.assertNotEqual(a['inputDigest'], b['inputDigest'])

    def test_input_digest_covers_unresolved_results_too(self):
        a = run_task(task(refs=('q1', 'missing')), dict(EXPRS, q1='x == 1'), dict(m=MODEL))
        b = run_task(task(refs=('q1', 'missing')), dict(EXPRS, q1='x > 9'), dict(m=MODEL))
        self.assertEqual((a['status'], b['status']), ('unknown', 'unknown'))
        self.assertNotEqual(a['inputDigest'], b['inputDigest'])

    def test_reachability_digest_follows_initial_transition_and_inputs(self):
        tm = dict(TM_SPEC)
        base = run_task(reach_task(), EXPRS, dict(tm=tm))['inputDigest']
        changed = [dict(tm, initialPredicate=['x == 1']),
                   dict(tm, transitionPredicate=['x == 0 && next_x == 2']),
                   dict(tm, inputRefs={'i': dict(type='Bool')})]
        for variant in changed:
            self.assertNotEqual(run_task(reach_task(), EXPRS, dict(tm=variant))['inputDigest'], base)

    def test_cancel_during_enumeration_yields_canceled(self):
        calls = {'n': 0}

        def cancel():
            calls['n'] += 1
            return calls['n'] > 1

        r = run_task(task('satisfiability', ('bad',)), EXPRS, dict(m=MODEL), cancel=cancel)
        self.assertEqual((r['status'], r['witness']), ('canceled', None))
        self.assertGreater(calls['n'], 1)

    def test_cancel_during_reachability_yields_canceled(self):
        calls = {'n': 0}

        def cancel():
            calls['n'] += 1
            return calls['n'] > 1

        r = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC), cancel=cancel)
        self.assertEqual(r['status'], 'canceled')
        self.assertFalse(sr.ReachabilityCache().put(dict(reach_task(), snapshotId='s', profileId='p'), r))


class ReachabilityAssumptionAndWitnessTests(unittest.TestCase):
    def test_unversioned_transition_model_is_not_executed(self):
        tm = {k: v for k, v in TM_SPEC.items() if k != 'profileId'}
        result = run_task(reach_task(), EXPRS, dict(tm=tm))
        self.assertEqual((result['status'], result['witness']), ('unknown', None))
        self.assertIn(dict(code='MODEL_SCOPE_UNDEFINED', key='profileId'), result['diagnostics'])

    INPUT_MODEL = dict(states={'x': dict(type='Int', min=0, max=1)}, inputs={'i': dict(type='Int', min=0, max=1)},
                       initial=['x == 0'], domainRef='clk_main', assumptionRefs=[], sourceLayer='spec',
                       snapshotId='s', profileId='p',
                       transition=['(i == 0 && next_x == 0) || (i == 1 && next_x == 1)'])

    def test_reachability_assumption_status_is_consistent_or_inconsistent(self):
        r = run_task(reach_task(assumptions=[assume('approved', 'bad')]), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual((r['status'], r['assumptionStatus']), ('unknown', 'inconsistent'))
        r = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual((r['status'], r['assumptionStatus']), ('sat', 'consistent'))

    def test_reachability_witness_carries_input_values_per_step(self):
        t = task('reachability', ('one',), transitionModelRef='tm', bound=2, assumptions=[])
        r = run_task(t, dict(EXPRS, one='x == 1'), dict(m=MODEL, tm=self.INPUT_MODEL))
        self.assertEqual(r['status'], 'sat')
        self.assertEqual([w for w in r['witness'] if w['variableId'] == 'i'],
                         [dict(variableId='i', type='Int', value=1, time=0)])
        self.assertEqual([(w['variableId'], w['time']) for w in r['witness'] if w['variableId'] == 'x'], [('x', 0), ('x', 1)])

    def test_tampered_input_in_reach_witness_is_error(self):
        m = dict(self.INPUT_MODEL, id='R', bound=2, target='x == 1')
        r = reach(m)
        self.assertEqual((r['status'], r['witness']), ('sat', [dict(x=0, i=1), dict(x=1)]))
        self.assertEqual(sr.validate_witness(m, r)['status'], 'sat')
        for path in ([dict(x=0, i=0), dict(x=1)], [dict(x=0), dict(x=1)]):
            self.assertEqual(sr.validate_witness(m, dict(r, witness=path))['status'], 'error', path)
        out = sr.validate_witness(m, dict(r, witness=[dict(x=0, i=1), dict(x=1, i=99)]))
        self.assertEqual(out['status'], 'error')
        self.assertEqual(out['diagnostics'][-1]['code'], 'WITNESS_MODEL_MISMATCH')

    def test_unresolved_transition_model_assumption_ref_is_unknown(self):
        r = run_task(reach_task(), EXPRS, dict(tm=dict(TM_SPEC, assumptionRefs=['NOPE'])))
        self.assertEqual(r['status'], 'unknown')
        self.assertIn(dict(code='UNRESOLVED_REF', ref='NOPE'), r['diagnostics'])


class ContractGapTests(unittest.TestCase):
    def test_transition_model_ref_and_bound_types_are_validated(self):
        for bad in (dict(transitionModelRef=['tm']), dict(transitionModelRef=''), dict(bound='2'), dict(bound=-1)):
            t = task('gap', **bad)
            self.assertTrue(validate_task(t), bad)
            self.assertEqual(run(t)['status'], 'error', bad)
        self.assertEqual(validate_task(task('gap', transitionModelRef='tm', bound=2)), [])

    def test_undefined_legal_domain_is_unknown_not_decided(self):
        model = {k: v for k, v in MODEL.items() if k != 'domain'}
        r = run_task(task(), EXPRS, dict(m=model))
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('LEGAL_DOMAIN_UNDEFINED', [d['code'] for d in r['diagnostics']])

    def test_unsupported_variable_type_is_unknown(self):
        r = run_task(task(), EXPRS, dict(m=dict(variables={'x': dict(type='Logic4')}, domain=[])))
        self.assertEqual(r['status'], 'unknown')
        self.assertIn(dict(code='UNSUPPORTED_VARIABLE_TYPE', variable='x'), r['diagnostics'])
        r = run_task(reach_task(), EXPRS, dict(tm=dict(TM_SPEC, stateRefs={'x': dict(type='Logic4')})))
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('UNSUPPORTED_VARIABLE_TYPE', [d['code'] for d in r['diagnostics']])

    def test_model_of_other_profile_or_snapshot_is_unknown_and_matching_one_is_used(self):
        for extra in (dict(profileId='P2'), dict(snapshotId='S2')):
            r = run_task(task(), EXPRS, dict(m=dict(MODEL, **extra)))
            self.assertEqual(r['status'], 'unknown', extra)
            self.assertIn('MODEL_SCOPE_MISMATCH', [d['code'] for d in r['diagnostics']])
        self.assertEqual(run_task(task(), EXPRS, dict(m=dict(MODEL, profileId='p', snapshotId='s')))['status'], 'sat')

    def test_results_of_another_solver_version_are_retired_to_history(self):
        cache, t = sr.ReachabilityCache(), keyed(bs_task('gap', ['x < 3', 'x > 3']))
        self.assertTrue(cache.put(t, solve(t)))
        self.assertEqual(cache.retire_stale(SOLVER_VERSION), 0)
        self.assertEqual(cache.retire_stale('enum-2'), 1)
        self.assertIsNone(cache.get(t))
        self.assertEqual((cache.history[0]['stale'], cache.history[0]['status'], cache.history[0]['currentSolverVersion']),
                         (True, 'sat', 'enum-2'))


class AssumptionResolutionAndEvidenceTests(unittest.TestCase):
    def test_model_ref_to_unapproved_assumption_is_unknown(self):
        r = run_task(reach_task(assumptions=[assume('draft', 'q1')]), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual((r['status'], r['witness']), ('unknown', None))
        self.assertIn(dict(code='ASSUMPTION_NOT_APPROVED', ref='A1'), r['diagnostics'])

    def test_approved_assumption_not_referenced_by_model_is_not_applied(self):
        tm = dict(TM_SPEC, assumptionRefs=[])
        r = run_task(reach_task(assumptions=[assume('approved', 'bad')]), EXPRS, dict(tm=tm))
        self.assertEqual(r['status'], 'sat')
        self.assertIn(dict(code='ASSUMPTION_NOT_IN_MODEL', assumption='A1'), r['diagnostics'])

    def test_assumption_search_limit_makes_sat_unknown_not_decided(self):
        t, exprs = dict(reach_task(bound=0), resourceLimit=10), dict(EXPRS, tgt='x == 0')
        r = run_task(t, exprs, dict(tm=TM_SPEC))
        self.assertEqual((r['status'], r['assumptionStatus'], r['witness']), ('unknown', 'unknown', None))
        self.assertIn('ASSUMPTION_SEARCH_LIMIT', [d['code'] for d in r['diagnostics']])
        self.assertEqual(run_task(dict(t, resourceLimit=10000), exprs, dict(tm=TM_SPEC))['status'], 'sat')

    def test_sat_at_initial_state_with_inconsistent_assumption_is_unknown(self):
        t = dict(reach_task(assumptions=[assume('approved', 'bad')]), bound=0)
        r = run_task(t, dict(EXPRS, tgt='x == 0'), dict(tm=TM_SPEC))
        self.assertEqual((r['status'], r['assumptionStatus'], r['witness']), ('unknown', 'inconsistent', None))

    def test_result_keeps_resolved_inputs_and_saves_to_run_record(self):
        from bounded_solver import load_run, save_run
        import tempfile
        r = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual(r['reproduction']['resolved']['assumptions'],
                         [dict(id='A1', expr='x < 3', reviewState='approved')])
        with tempfile.TemporaryDirectory() as folder:
            record = load_run(save_run(folder, r))
        self.assertEqual(record['result']['reproduction']['resolved'], r['reproduction']['resolved'])
        self.assertEqual(record['result']['status'], 'sat')

    def test_invalidate_keeps_stale_history(self):
        cache, t = sr.ReachabilityCache(), keyed(bs_task('gap', ['x < 3', 'x > 3']))
        self.assertTrue(cache.put(t, solve(t)))
        self.assertEqual(cache.invalidate('S1'), 1)
        self.assertIsNone(cache.get(t))
        self.assertEqual((cache.history[-1]['stale'], cache.history[-1]['staleReason'], cache.history[-1]['status']),
                         (True, 'INVALIDATED', 'sat'))

    def test_cache_hit_requires_matching_resolved_input_digest(self):
        cache, t = sr.ReachabilityCache(), reach_task()
        r = run_task(t, EXPRS, dict(tm=TM_SPEC))
        self.assertTrue(cache.put(t, r, input_digest=r['inputDigest']))
        self.assertEqual(cache.get(t, r['inputDigest'])['status'], 'sat')
        self.assertIsNone(cache.get(t))
        changed = run_task(t, EXPRS, dict(tm=dict(TM_SPEC, transitionPredicate=['x == 0 && next_x == 2'])))
        self.assertIsNone(cache.get(t, changed['inputDigest']))


class AssumptionRefAndStaleTests(unittest.TestCase):
    def test_engine_refuses_unresolved_or_unapproved_assumption_refs(self):
        got = reach(dict(chain(3), assumptionRefs=['MISSING']))
        self.assertEqual(got['status'], 'unknown')
        self.assertIn(dict(code='UNRESOLVED_REF', ref='MISSING'), got['diagnostics'])
        draft = dict(chain(3), assumptions=[dict(id='A1', expr='n < 9', reviewState='draft')], assumptionRefs=['A1'])
        got = reach(draft)
        self.assertEqual(got['status'], 'unknown')
        self.assertIn(dict(code='ASSUMPTION_NOT_APPROVED', ref='A1'), got['diagnostics'])

    def test_contradicting_assumption_turns_unsat_into_unknown_and_no_exclusion(self):
        model = dict(chain(3), assumptions=[dict(id='A1', expr='n > 8', reviewState='approved')], assumptionRefs=['A1'])
        got = reach(model)
        self.assertEqual((got['status'], got['assumptionStatus']), ('unknown', 'inconsistent'))
        self.assertIn('ASSUMPTION_NOT_CONSISTENT', [d['code'] for d in got['diagnostics']])
        t = reach_task(assumptions=[assume('approved', 'bad')], bound=1)
        view = sr.run_reachability(t, EXPRS, dict(tm=TM_SPEC))
        self.assertEqual((view['status'], view['assumptionStatus']), ('unknown', 'inconsistent'))
        self.assertIsNone(sr.exclusion_candidate(None, run_task(t, EXPRS, dict(tm=TM_SPEC))))

    def test_missing_domain_ref_is_unknown_not_decided(self):
        tm = {k: v for k, v in TM_SPEC.items() if k != 'domainRef'}
        r = run_task(reach_task(), EXPRS, dict(tm=tm))
        self.assertEqual((r['status'], r['witness']), ('unknown', None))
        self.assertIn('DOMAIN_UNDEFINED', [d['code'] for d in r['diagnostics']])

    def test_reachability_view_keeps_reproduction_of_its_input(self):
        view = sr.run_reachability(reach_task(bound=1), EXPRS, dict(tm=TM_SPEC))
        self.assertEqual((view['reproduction']['inputDigest'], view['reproduction']['entry']),
                         (view['inputDigest'], 'run_task'))

    def test_version_change_marks_saved_run_stale_and_keeps_its_result(self):
        import tempfile
        from bounded_solver import load_run, mark_stale_runs, save_run
        current = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        older = dict(current, solverVersion='enum-0', reproduction=dict(current['reproduction'], solverVersion='enum-0'))
        with tempfile.TemporaryDirectory() as folder:
            current_path = save_run(folder, current)
            older_path = save_run(folder, older)
            self.assertEqual(mark_stale_runs(folder, SOLVER_VERSION), 1)
            self.assertNotIn('stale', load_run(current_path))
            record = load_run(older_path)
            self.assertEqual((record['stale'], record['staleReason'], record['currentSolverVersion']),
                             (True, 'SOLVER_VERSION_CHANGED', SOLVER_VERSION))
            self.assertEqual(record['result'], older)
            self.assertEqual(mark_stale_runs(folder, SOLVER_VERSION), 0)
        self.assertEqual(mark_stale_runs('never-created-folder', SOLVER_VERSION), 0)

    def test_snapshot_or_profile_change_marks_saved_run_stale(self):
        import tempfile
        from bounded_solver import load_run, mark_stale_runs, save_run
        current = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        with tempfile.TemporaryDirectory() as folder:
            path = save_run(folder, current)
            self.assertEqual(mark_stale_runs(folder, SOLVER_VERSION, snapshot_id='s'), 0)
            self.assertEqual(mark_stale_runs(folder, SOLVER_VERSION, profile_id='p'), 0)
            self.assertEqual(mark_stale_runs(folder, SOLVER_VERSION, snapshot_id='s2'), 1)
            record = load_run(path)
            self.assertEqual((record['stale'], record['staleReason']), (True, 'SNAPSHOT_CHANGED'))
            self.assertEqual(record['result'], current)
        with tempfile.TemporaryDirectory() as folder:
            path = save_run(folder, current)
            self.assertEqual(mark_stale_runs(folder, SOLVER_VERSION, profile_id='p2'), 1)
            self.assertEqual(load_run(path)['staleReason'], 'PROFILE_CHANGED')

    def test_run_task_record_is_replayed_to_same_result(self):
        import tempfile
        from bounded_solver import load_run, replay, save_run
        r = run_task(reach_task(), EXPRS, dict(tm=TM_SPEC))
        with tempfile.TemporaryDirectory() as folder:
            record = load_run(save_run(folder, r))
        self.assertEqual(replay(record)['reproduced'], True)

    def test_partial_invalidation_keeps_partial_in_history(self):
        cache, t = sr.ReachabilityCache(), keyed(bs_task('gap', ['x < 3']))
        partial = dict(status='canceled', taskId='T')
        cache.save_partial(t, partial)
        self.assertEqual(cache.invalidate(snapshot_id='S1'), 0)
        self.assertEqual(cache.partials, {})
        self.assertEqual(cache.history[-1], dict(partial, stale=True, staleReason='INVALIDATED'))


class RunTaskTableAndResolvedKeyTests(unittest.TestCase):
    def test_run_task_solve_witness_becomes_labelled_table_with_provenance(self):
        t = task()
        r = run(t)
        table = sr.witness_table(t, r)
        self.assertEqual(table['rows'], [dict(time=0, x=3)])
        self.assertEqual(table['columns'], ['time', 'x'])
        self.assertEqual((table['lane'], table['origin'], table['evidence'], table['simulated']),
                         ('solver_witness', 'solver', False, False))
        self.assertEqual((table['snapshotId'], table['profileId'], table['taskId']), ('s', 'p', 'T1'))
        self.assertEqual(table['inputDigest'], r['inputDigest'])

    def test_run_task_reach_witness_becomes_one_row_per_time(self):
        t = reach_task()
        table = sr.witness_table(t, run_task(t, EXPRS, dict(tm=TM_SPEC)))
        self.assertEqual([row['time'] for row in table['rows']], [0, 1, 2])
        self.assertEqual([row['x'] for row in table['rows']], [0, 1, 2])

    def test_run_task_without_witness_has_no_table(self):
        self.assertIsNone(sr.witness_table(task(), run(task(assumptions=[assume('approved')]))))
        self.assertIsNone(sr.witness_table(task(), run(task(refs=('q1', 'missing')))))

    def test_resolved_query_content_changes_cache_key_and_misses(self):
        t = keyed(task('satisfiability', ('q1',)))
        first = run_task(t, dict(EXPRS, q1='x == 1'), dict(m=MODEL))
        other = run_task(t, dict(EXPRS, q1='x == 2'), dict(m=MODEL))
        cache = sr.ReachabilityCache()
        self.assertTrue(cache.put(t, first, resolved=first['reproduction']['resolved']))
        self.assertIsNotNone(cache.get(t, resolved=first['reproduction']['resolved']))
        self.assertIsNone(cache.get(t, resolved=other['reproduction']['resolved']))
        self.assertNotEqual(sr.cache_key(t, resolved=first['reproduction']['resolved']),
                            sr.cache_key(t, resolved=other['reproduction']['resolved']))

    def test_resolved_assumption_and_model_content_change_cache_key(self):
        t = keyed(task('satisfiability', ('q1',)), assumptions=[assume('approved', 'q2')])
        base = run_task(t, EXPRS, dict(m=MODEL))['reproduction']['resolved']
        changed_assumption = run_task(t, dict(EXPRS, q2='x < 1'), dict(m=MODEL))['reproduction']['resolved']
        wider = dict(MODEL, variables={'x': dict(type='Int', min=0, max=9)})
        changed_model = run_task(t, EXPRS, dict(m=wider))['reproduction']['resolved']
        key = sr.cache_key(t, resolved=base)
        self.assertNotEqual(sr.cache_key(t, resolved=changed_assumption), key)
        self.assertNotEqual(sr.cache_key(t, resolved=changed_model), key)

    def test_resolved_key_still_separates_snapshot_and_profile(self):
        t = keyed(task('satisfiability', ('q1',)))
        resolved = run_task(t, EXPRS, dict(m=MODEL))['reproduction']['resolved']
        key = sr.cache_key(t, resolved=resolved)
        self.assertNotEqual(sr.cache_key(dict(t, snapshotId='S2'), resolved=resolved), key)
        self.assertNotEqual(sr.cache_key(dict(t, profileId='P2'), resolved=resolved), key)


class ReviewGapTests(unittest.TestCase):
    def test_expectation_conflict_counterexample_passes_and_tampered_one_is_error(self):
        t = dict(id='E1', kind='expectation_conflict', variables={'x': dict(type='Int', min=0, max=7)},
                 domain=[], assumptions=[], queries=['x < 4', 'x > 2'], maxAssignments=100, timeoutMs=2000,
                 expectations=[dict(observation='o', type='Bool', time=1, value=True),
                               dict(observation='o', type='Bool', time=1, value=False)])
        found = solve(t)
        self.assertEqual((found['status'], found['witness']), ('sat', {'x': 3}))
        self.assertEqual(sr.validate_witness(t, found)['status'], 'sat')
        tampered = sr.validate_witness(t, dict(found, witness={'x': 0}))
        self.assertEqual((tampered['status'], tampered['witness']), ('error', None))
        self.assertEqual(tampered['diagnostics'][-1]['code'], 'WITNESS_MODEL_MISMATCH')

    def test_expectation_conflict_without_one_expectation_per_condition_is_error(self):
        t = dict(id='E2', kind='expectation_conflict', variables={'x': dict(type='Int', min=0, max=7)},
                 domain=[], assumptions=[], queries=['x < 4', 'x > 2'], maxAssignments=100, timeoutMs=2000,
                 expectations=[dict(observation='o', type='Bool', time=1, value=True)])
        checked = sr.validate_witness(t, dict(status='sat', witness={'x': 3}))
        self.assertEqual(checked['status'], 'error')
        self.assertIn('invalid witness', checked['diagnostics'][-1]['detail'][0])

    def test_solver_task_cache_needs_input_digest_and_misses_when_content_changes(self):
        t = keyed(task('satisfiability', ('q1',)))
        first = run_task(t, EXPRS, dict(m=MODEL))
        changed = run_task(t, dict(EXPRS, q1='x == 2'), dict(m=MODEL))
        cache = sr.ReachabilityCache()
        self.assertTrue(cache.put(t, first, input_digest=first['inputDigest']))
        self.assertIsNone(cache.get(t))
        self.assertEqual(cache.get(t, input_digest=first['inputDigest'])['status'], 'sat')
        self.assertIsNone(cache.get(t, input_digest=changed['inputDigest']))

    def test_run_task_cancel_stops_worker_and_keeps_partial_in_cache(self):
        big = dict(id='B1', kind='satisfiability', snapshotId='S1', profileId='P1', modelDigest='m',
                   assumptions=[], queryExprRef=['q1'], timeoutMs=10 ** 6, resourceLimit=10 ** 7, adapterVersion='a1')
        models = dict(m=dict(variables={'x': dict(type='Int', min=0, max=999999)}, domain=[]))
        polls = []

        def cancel():
            polls.append(1)
            return len(polls) > 3

        cache = sr.ReachabilityCache()
        result = run_task(big, dict(q1='x < 0'), models, cancel=cancel, cache=cache)
        self.assertEqual(result['status'], 'canceled')
        self.assertEqual(len(cache.partials), 1)
        partial = next(iter(cache.partials.values()))
        self.assertEqual((partial['status'], partial['workerStopped'], partial['partial']), ('canceled', True, True))


if __name__ == '__main__':
    unittest.main()
