import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from token_budget import (BudgetStop, BudgetStore, RunGuard, RunStats, SizePolicy, WorkloadPolicies,
                          approve_correction, build_manifest, calibrate, comparison_table, effective_profile,
                          estimate_tokens, plan_manifest, planner_settings, record_actual, request_resplit,
                          resplit_in_planner, split_units, validate_profile)

PROFILE = {'profileId': 'MODEL-A', 'revision': 1, 'contextLimit': 32768, 'inputLimit': None,
           'outputLimit': 8192, 'reasoningAccounting': 'IN_OUTPUT', 'status': 'UNVERIFIED'}
EST = {'system': 1000, 'instruction': 1000, 'context': 3000, 'schema': 1000, 'tool': 1000,
       'primary': 5000, 'output': 6000, 'reasoning': None, 'safety': 3000}


def man(profile=PROFILE, quality=2000, **over):
    return build_manifest(profile, 'T', 'DENSE_TABLE', dict(EST, **over), quality)


class Budget(unittest.TestCase):
    def test_capacity_residual_and_quality_cap(self):
        m = man(quality=100000)
        self.assertEqual(m['primaryLimit'], 16768)
        self.assertEqual(man()['primaryLimit'], 2000)
        self.assertIn('PROFILE_UNVERIFIED', m['diagnostics'])

    def test_reasoning_not_double_counted(self):
        self.assertEqual(man(reasoning=5000, quality=100000)['primaryLimit'], 16768)
        sep = dict(PROFILE, reasoningAccounting='SEPARATE')
        self.assertEqual(man(sep, 100000, reasoning=5000)['primaryLimit'], 11768)

    def test_unknown_never_zero(self):
        m = man(tool=None)
        self.assertEqual((m['status'], m['primaryLimit']), ('UNKNOWN', None))
        self.assertIn('UNKNOWN_TOOL', m['diagnostics'])
        sep = dict(PROFILE, reasoningAccounting='SEPARATE')
        self.assertIn('UNKNOWN_REASONING', man(sep)['diagnostics'])
        self.assertEqual(man(primary=None)['status'], 'UNKNOWN')
        self.assertIn('UNKNOWN_PRIMARY', man(primary=None)['diagnostics'])

    def test_input_limit_and_output_reserve(self):
        m = man(dict(PROFILE, inputLimit=8000), 100000)
        self.assertEqual(m['primaryLimit'], 1000)
        m = man(output=9000)
        self.assertEqual(m['status'], 'BLOCKED')
        self.assertIn('OUTPUT_RESERVE_EXCEEDS_LIMIT', m['diagnostics'])

    def test_negative_residual_blocked(self):
        m = man(context=30000)
        self.assertEqual((m['status'], m['primaryLimit']), ('BLOCKED', 0))

    def test_resplit_flag(self):
        self.assertIn('RESPLIT_REQUIRED', man()['diagnostics'])


class Estimate(unittest.TestCase):
    def test_kinds_differ_and_bounds(self):
        text = 'abcdefghij' * 10
        a = estimate_tokens(text, 'ENGLISH')
        b = estimate_tokens(text, 'SYSTEMVERILOG')
        self.assertNotEqual(a['method'], b['method'])
        self.assertGreater(estimate_tokens('あ' * 100, 'JAPANESE')['tokens'], a['tokens'])
        self.assertIsNone(estimate_tokens('', 'IMAGE')['tokens'])
        self.assertGreater(a['errorBound'], 0)


class Split(unittest.TestCase):
    def test_split_preserves_iterators_and_rejects_duplicate_obligations(self):
        units = [('a', 3, ['x']), ('b', 5, ['y'])]
        self.assertEqual(split_units(iter(units), 4), {'tasks': [['a']], 'blocked': ['b']})
        with self.assertRaises(ValueError):
            split_units([('a', 1, ['x']), ('b', 1, ['x'])], 4)
        with self.assertRaises(ValueError):
            split_units([('a', -1, ['x'])], 4)

    def test_obligations_preserved_and_oversize_blocked(self):
        units = [('a', 900, {1}), ('b', 900, {2}), ('c', 5000, {3}), ('d', 100, {4})]
        r = split_units(units, 2000)
        self.assertEqual(r['tasks'], [['a', 'b', 'd']])
        self.assertEqual(r['blocked'], ['c'])
        self.assertEqual(split_units(units[:2], 1000)['tasks'], [['a'], ['b']])


class Policy(unittest.TestCase):
    def runs(self, n, **kw):
        return [dict({'fingerprint': 'f1', 'qualityOk': True}, **kw) for _ in range(n)]

    def test_shrink_on_truncation(self):
        p = SizePolicy()
        pr = p.propose(self.runs(1, truncated=True), 'f1')
        self.assertEqual((pr['action'], pr['limit']), ('SHRINK', 1000))

    def test_no_growth_without_approval_or_samples(self):
        p = SizePolicy()
        self.assertEqual(p.propose(self.runs(1), 'f1', True)['action'], 'KEEP')
        self.assertEqual(p.propose(self.runs(5), 'f1', False)['action'], 'KEEP')
        self.assertEqual(p.propose(self.runs(5), 'f1', True)['action'], 'GROW')

    def test_stale_fingerprint_ignored(self):
        self.assertEqual(SizePolicy().propose(self.runs(5), 'f2', True)['action'], 'KEEP')
        self.assertEqual(SizePolicy().propose(self.runs(5, truncated=True), 'f2')['action'], 'KEEP')

    def test_history_and_rollback(self):
        p = SizePolicy()
        pr = p.propose(self.runs(1, missingObligations=['O1']), 'f1')
        self.assertFalse(p.apply(pr, False))
        self.assertTrue(p.apply(pr, True))
        self.assertEqual(p.limit, 1000)
        p.rollback()
        self.assertEqual((p.limit, p.revision, len(p.history)), (2000, 3, 3))


VERIFIED = dict(PROFILE, status='VERIFIED', provider='prov-x', model='model-a', version='v1', client='api',
                historyCompression='NONE', supportsImages=True, verifiedAt='2026-12-01T00:00:00Z',
                tokenizerId=None)
DEF_SEP = {'input': 'prompt', 'cached': 'INCLUDED_IN_INPUT', 'output': 'completion', 'reasoning': 'IN_OUTPUT'}


class ProfileFields(unittest.TestCase):
    def test_verified_requires_provenance(self):
        validate_profile(VERIFIED)
        for key in ('provider', 'model', 'version', 'client', 'historyCompression', 'supportsImages', 'verifiedAt'):
            with self.assertRaises(ValueError, msg=key):
                validate_profile(dict(VERIFIED, **{key: None}))

    def test_type_and_status_checks(self):
        for bad in ({'status': 'MAYBE'}, {'supportsImages': 'yes'}, {'provider': 3}, {'contextLimit': 0}):
            with self.assertRaises(ValueError, msg=bad):
                validate_profile(dict(VERIFIED, **bad))

    def test_unverified_reduces_limits_and_images(self):
        eff = effective_profile(dict(PROFILE, supportsImages=True, inputLimit=8000))
        self.assertEqual((eff['contextLimit'], eff['outputLimit'], eff['inputLimit']), (16384, 4096, 4000))
        self.assertFalse(eff['supportsImages'])
        self.assertEqual(effective_profile(VERIFIED)['contextLimit'], 32768)

    def test_plan_manifest_conservative_vs_verified(self):
        pol = WorkloadPolicies()
        est = dict(EST, output=3000)
        a = plan_manifest(PROFILE, 'T', 'FSM', est, pol)
        b = plan_manifest(VERIFIED, 'T', 'FSM', est, pol)
        self.assertEqual((a['capacityResidual'], b['capacityResidual']), (3384, 19768))
        self.assertIn('CONSERVATIVE_PROFILE_APPLIED', a['diagnostics'])
        self.assertNotIn('CONSERVATIVE_PROFILE_APPLIED', b['diagnostics'])
        self.assertIn('PROFILE_FIELD_UNKNOWN:provider', a['diagnostics'])
        self.assertEqual(plan_manifest(PROFILE, 'T', 'FSM', EST, pol)['status'], 'BLOCKED')

    def test_profile_change_reevaluates_old_manifests(self):
        store = BudgetStore()
        store.save_manifest(man(quality=100000))
        self.assertEqual(store.reevaluate(PROFILE), [])
        new = dict(PROFILE, revision=2, contextLimit=40000, outputLimit=16000)
        changes = store.reevaluate(new)
        self.assertEqual(len(changes), 1)
        self.assertEqual((changes[0]['oldPrimaryLimit'], changes[0]['newPrimaryLimit']), (16768, 4000))
        self.assertEqual(store.reevaluate(dict(new, contextLimit=20000, revision=3))[0]['newStatus'], 'BLOCKED')
        self.assertEqual(changes[0]['resplit']['reason'], 'BUDGET_EXCEEDED')
        self.assertEqual([m['version'] for m in store.history('T')], [1, 2, 3])
        self.assertEqual(store.basis('T', 2)['profileRevision'], 2)
        self.assertEqual(store.reevaluate(dict(new, contextLimit=20000, revision=3)), [])


class ActualUsage(unittest.TestCase):
    def measured(self, usage, definition=DEF_SEP, **over):
        return record_actual(man(quality=100000, **over), usage, definition)

    def test_actual_kept_separate_and_unknown_is_none(self):
        base = man(quality=100000)
        m = self.measured({'inputTokens': 15000, 'outputTokens': 7500})
        self.assertEqual(m['estimated'], base['estimated'])
        a = m['actualUsage']
        self.assertEqual((a['kind'], a['cachedInputTokens'], a['reasoningTokens']), ('MEASURED', None, None))
        self.assertEqual(a['definition'], DEF_SEP)
        self.assertIsNone(base['actualUsage'])

    def test_invalid_usage_and_definition(self):
        with self.assertRaises(ValueError):
            self.measured({'inputTokens': -1})
        with self.assertRaises(ValueError):
            self.measured({'inputTokens': 1.5})
        with self.assertRaises(ValueError):
            self.measured({}, {'input': 'x'})

    def test_calibrate_raises_only_on_underestimate_and_needs_approval(self):
        cand = calibrate([self.measured({'inputTokens': 15000, 'outputTokens': 7500})])
        self.assertEqual((cand['input'], cand['output'], cand['approved']), (1.25, 1.25, False))
        over = calibrate([self.measured({'inputTokens': 6000, 'outputTokens': 3000})])
        self.assertEqual((over['input'], over['output']), (1.0, 1.0))
        self.assertEqual(over['observed']['input']['max'], 0.5)
        with self.assertRaises(ValueError):
            build_manifest(PROFILE, 'T', 'FSM', EST, 2000, correction=cand)
        with self.assertRaises(ValueError):
            approve_correction(cand, '')

    def test_correction_applied_next_budget(self):
        cand = approve_correction(calibrate([self.measured({'inputTokens': 15000, 'outputTokens': 7500})]), 'rev')
        m = build_manifest(PROFILE, 'T', 'FSM', EST, 100000, correction=cand)
        self.assertEqual(m['estimated']['context'], 3750)
        self.assertEqual(m['estimated']['output'], 7500)
        self.assertEqual(m['baseEstimated']['context'], 3000)
        self.assertEqual(m['primaryLimit'], 32768 - (8750 + 7500 + 3000))
        self.assertIsNone(build_manifest(PROFILE, 'T', 'FSM', dict(EST, tool=None), 2000, correction=cand)['primaryLimit'])

    def test_missing_and_mismatched_usage_skipped(self):
        none = calibrate([man(), self.measured({'inputTokens': None, 'outputTokens': None})])
        self.assertEqual((none['input'], none['output'], none['samples']), (1.0, 1.0, {'input': 0, 'output': 0}))
        codes = {d['code'] for d in none['diagnostics']}
        self.assertTrue({'NO_ACTUAL_USAGE', 'INPUT_NOT_COMPARABLE', 'OUTPUT_NOT_COMPARABLE'} <= codes)
        sep = dict(DEF_SEP, reasoning='SEPARATE')
        self.assertIn('USAGE_DEFINITION_MISMATCH', [d['code'] for d in calibrate(
            [self.measured({'inputTokens': 15000, 'outputTokens': 5000}, sep)])['diagnostics']])
        both = calibrate([self.measured({'inputTokens': 12000, 'outputTokens': 5000, 'reasoningTokens': 2500}, sep)])
        self.assertAlmostEqual(both['output'], 7500 / 6000)

    def test_cached_separate_is_added_to_input(self):
        d = dict(DEF_SEP, cached='SEPARATE')
        self.assertAlmostEqual(calibrate([self.measured({'inputTokens': 9000, 'cachedInputTokens': 6000,
                                                         'outputTokens': 6000}, d)])['input'], 1.25)
        self.assertEqual(calibrate([self.measured({'inputTokens': 9000, 'outputTokens': 6000}, d)])['input'], 1.0)

    def test_unknown_accounting_cannot_calibrate(self):
        definition = dict(DEF_SEP, cached='UNKNOWN', reasoning=None)
        result = calibrate([self.measured({'inputTokens': 15000, 'outputTokens': 7500}, definition)])
        self.assertEqual(result['samples'], {'input': 0, 'output': 0})
        self.assertEqual({d['code'] for d in result['diagnostics']},
                         {'INPUT_NOT_COMPARABLE', 'USAGE_DEFINITION_MISMATCH'})

    def test_separate_profile_excludes_reasoning_from_provider_output(self):
        profile = dict(PROFILE, reasoningAccounting='SEPARATE')
        measured = self.measured({'inputTokens': 12000, 'outputTokens': 7500, 'reasoningTokens': 2500},
                                 profile=profile, reasoning=2500)
        result = calibrate([measured])
        self.assertAlmostEqual(result['observed']['output']['max'], 5000 / 6000)
        missing = self.measured({'outputTokens': 7500}, profile=profile, reasoning=2500)
        self.assertEqual(calibrate([missing])['samples']['output'], 0)
        invalid = self.measured({'outputTokens': 10, 'reasoningTokens': 20}, profile=profile, reasoning=2500)
        self.assertEqual(calibrate([invalid])['samples']['output'], 0)

    def test_profile_revision_filter(self):
        m = self.measured({'inputTokens': 15000, 'outputTokens': 7500})
        self.assertEqual(calibrate([m], profile_revision=2)['samples']['input'], 0)


class WorkloadPolicy(unittest.TestCase):
    FP = 'f1'

    def stats(self, workload, size, n, **kw):
        s = RunStats()
        for _ in range(n):
            s.record(dict({'profileId': 'MODEL-A', 'profileRevision': 1, 'workload': workload, 'size': size,
                           'fingerprint': self.FP, 'qualityOk': True, 'structOk': True, 'truncated': False,
                           'seconds': 2.0}, **kw))
        return s

    def test_initial_range_and_per_workload_independence(self):
        pol = WorkloadPolicies({'FSM': 1000, 'CODE': 4000})
        self.assertEqual((pol.limit('FSM'), pol.limit('CODE'), pol.limit('SIMPLE_TEXT')), (1000, 4000, 2000))
        for bad in (500, 4001):
            with self.assertRaises(ValueError):
                WorkloadPolicies({'FSM': bad})
        pol.policies['FSM'].apply({'action': 'SHRINK', 'limit': 500, 'reason': 'x'}, True)
        self.assertEqual(pol.limit('CODE'), 4000)

    def test_manifest_uses_workload_limit_and_revision(self):
        pol = WorkloadPolicies({'FSM': 1000})
        m = plan_manifest(VERIFIED, 'T', 'FSM', EST, pol)
        self.assertEqual((m['primaryLimit'], m['policyRevision'], m['qualityPrimaryLimit']), (1000, 1, 1000))
        self.assertEqual(plan_manifest(VERIFIED, 'T', 'CODE', EST, pol)['primaryLimit'], 2000)

    def test_stats_aggregate_unknown_not_zero(self):
        s = self.stats('FSM', 2000, 2)
        s.record({'profileId': 'MODEL-A', 'profileRevision': 1, 'workload': 'FSM', 'size': 1000, 'fingerprint': self.FP})
        agg = s.aggregate('FSM')
        self.assertEqual((agg[2000]['runs'], agg[2000]['structOkRate'], agg[2000]['meanSeconds']), (2, 1.0, 2.0))
        self.assertIsNone(agg[1000]['structOkRate'])
        with self.assertRaises(ValueError):
            s.record({'profileId': 'M', 'workload': 'NOPE', 'size': 1, 'fingerprint': 'f', 'profileRevision': 1})
        with self.assertRaises(ValueError):
            s.record({'workload': 'FSM'})

    def evaluate(self, pol, sizes=(500, 1000, 2000, 4000)):
        # synthetic golden-fixture results (not measurements)
        for size, r, p, m in zip((500, 1000, 2000, 4000), (0.95, 0.94, 0.93, 0.80), (0.9, 0.9, 0.9, 0.7), (0.9, 0.9, 0.9, 0.6)):
            if size in sizes:
                pol.attach_evaluation('FSM', size, 'golden-fifo-synthetic', r, p, m, self.FP)

    def test_growth_needs_evaluation_and_approval(self):
        pol, s = WorkloadPolicies({'FSM': 1000}), self.stats('FSM', 1000, 5)
        self.assertEqual(pol.propose('FSM', s, 'MODEL-A', self.FP, True)['reason'], 'EVALUATION_MISSING')
        self.evaluate(pol)
        self.assertEqual(pol.propose('FSM', s, 'MODEL-A', self.FP, False)['action'], 'KEEP')
        pr = pol.propose('FSM', s, 'MODEL-A', self.FP, True)
        self.assertEqual((pr['action'], pr['limit']), ('GROW', 2000))
        self.assertEqual(pr['comparison']['proposed']['recall'], 0.93)
        self.assertFalse(pol.apply('FSM', pr, False))
        self.assertTrue(pol.apply('FSM', pr, True))
        self.assertEqual(pol.policies['FSM'].history[-1]['evaluation']['current']['size'], 1000)

    def test_stale_evaluation_fingerprint_not_reused(self):
        pol, s = WorkloadPolicies({'FSM': 1000}), self.stats('FSM', 1000, 5)
        self.evaluate(pol)
        self.assertEqual(pol.propose('FSM', s, 'MODEL-A', 'other', True)['action'], 'KEEP')
        self.assertIsNone(pol.evaluation('FSM', 1000, 'other'))

    def test_truncation_shrinks_per_workload_only(self):
        pol, s = WorkloadPolicies(), self.stats('FSM', 2000, 1, truncated=True)
        self.assertEqual(pol.propose('FSM', s, 'MODEL-A', self.FP)['action'], 'SHRINK')
        self.assertEqual(pol.propose('CODE', s, 'MODEL-A', self.FP)['action'], 'KEEP')

    def test_invalid_evaluation_and_unknown_workload(self):
        pol = WorkloadPolicies()
        with self.assertRaises(ValueError):
            pol.attach_evaluation('FSM', 500, 'f', 1.5, 0.9, 0.9, 'f1')
        with self.assertRaises(ValueError):
            pol.attach_evaluation('NOPE', 500, 'f', 0.9, 0.9, 0.9, 'f1')

    def test_comparison_table_500_1000_2000_4000(self):
        pol, s = WorkloadPolicies(), self.stats('FSM', 1000, 3)
        self.evaluate(pol, sizes=(500, 1000, 2000))
        rows = comparison_table(pol, s, 'FSM', self.FP, 'MODEL-A')
        self.assertEqual([r['size'] for r in rows], [500, 1000, 2000, 4000])
        self.assertEqual((rows[1]['recall'], rows[1]['runs'], rows[1]['mutationDetection']), (0.94, 3, 0.9))
        self.assertEqual((rows[3]['recall'], rows[3]['runs']), (None, 0))
        self.assertGreater(rows[0]['recall'], rows[2]['recall'])


class Persistence(unittest.TestCase):
    def test_versions_basis_and_file_reopen(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / 'b.sqlite')
            store = BudgetStore(path)
            self.assertEqual(store.save_manifest(man(), 'first'), 1)
            self.assertEqual(store.save_manifest(man(quality=100000), 'second'), 2)
            store.close()
            again = BudgetStore(path)
            try:
                self.assertEqual(again.latest('T')['primaryLimit'], 16768)
                self.assertEqual(again.history('T')[0]['primaryLimit'], 2000)
                basis = again.basis('T', 1)
                self.assertEqual((basis['note'], basis['profileRevision'], basis['reserve']), ('first', 1, 9000))
                self.assertIn('PROFILE_UNVERIFIED', basis['diagnostics'])
                self.assertIsNone(again.latest('missing'))
            finally:
                again.close()

    def test_unknown_manifest_is_saved_as_unknown(self):
        store = BudgetStore()
        store.save_manifest(man(tool=None))
        self.assertEqual(store.latest('T')['status'], 'UNKNOWN')
        self.assertIsNone(store.latest('T')['capacityResidual'])


class Sec009Link(unittest.TestCase):
    def inputs(self, n=6):
        occ = [dict(occurrenceId='O%d' % i, order=i, tokens=1000, groupId='G%d' % i) for i in range(n)]
        obs = [dict(occurrenceId='O%d' % i, perspectiveId=p, revision=1) for i in range(n) for p in ('P1', 'P2')]
        return dict(scopeId='S', occurrences=occ, obligations=obs)

    def test_planner_settings_and_resplit_keep_obligations(self):
        import ai_task_planner as P
        s = planner_settings(dict(PROFILE, inputLimit=9000), 4000)
        self.assertEqual(s['model'], {'contextLimit': 4500, 'outputLimit': 4096})
        s = planner_settings(VERIFIED, 4000)
        inp = dict(self.inputs(), **s)
        plan = P.plan_tasks(inp)
        self.assertEqual(P.check_assignment(plan), [])
        task = plan['tasks'][0]
        est = dict(EST, primary=task['budget']['primaryTokensEstimate'])
        m = build_manifest(VERIFIED, task['taskId'], 'FSM', est, 500)
        req = request_resplit(m)
        self.assertEqual(req['reason'], 'BUDGET_EXCEEDED')
        children = resplit_in_planner(plan, req, inp['occurrences'])
        self.assertTrue(children)
        self.assertEqual(P.check_assignment(plan), [])
        self.assertIsNone(request_resplit(man(quality=100000, primary=100)))

    def test_blocked_units_go_to_ledger(self):
        store = BudgetStore()
        units = [('a', 900, {('O1', 'P1')}), ('c', 5000, {('O3', 'P1'), ('O3', 'P2')})]
        n = store.ledger_blocked('T', units, split_units(units, 2000))
        self.assertEqual(n, 2)
        rows = store.open_unprocessed('T')
        self.assertEqual([(r['occurrenceId'], r['perspectiveId']) for r in rows], [('O3', 'P1'), ('O3', 'P2')])
        self.assertEqual(rows[0]['reason'], 'BLOCKED_OVERSIZE')


class RunControl(unittest.TestCase):
    OBS = [('O1', 'P1'), ('O2', 'P1'), ('O3', 'P1')]

    def test_oversized_primary_cannot_start(self):
        with self.assertRaisesRegex(ValueError, 'split'):
            RunGuard(BudgetStore(), man(quality=1000), self.OBS)

    def guard(self):
        store = BudgetStore()
        return store, RunGuard(store, man(quality=100000), self.OBS)

    def test_within_budget_keeps_running(self):
        store, g = self.guard()
        self.assertTrue(g.charge(11000, 'tool'))
        self.assertIsNone(g.stopped)
        self.assertEqual(store.open_unprocessed(), [])

    def test_exceeding_stops_checkpoints_and_ledgers_remaining(self):
        store, g = self.guard()
        g.complete(('O1', 'P1'))
        g.note_compression()
        self.assertTrue(g.charge(11000))
        self.assertFalse(g.charge(1000, 'history'))
        cp = store.checkpoint(g.stopped['checkpointId'])
        self.assertEqual(cp['completed'], [['O1', 'P1']])
        self.assertEqual(cp['remaining'], [['O2', 'P1'], ['O3', 'P1']])
        self.assertEqual(cp['events'], ['HISTORY_COMPRESSED'])
        self.assertTrue(cp['reason'].startswith('BUDGET_EXCEEDED_RISK'))
        led = store.open_unprocessed()
        self.assertEqual([(r['occurrenceId']) for r in led], ['O2', 'O3'])
        self.assertEqual(led[0]['checkpointId'], cp['checkpointId'])
        with self.assertRaises(BudgetStop):
            g.charge(1)

    def test_unknown_growth_is_a_risk_not_zero(self):
        store, g = self.guard()
        self.assertFalse(g.charge(None, 'tool'))
        self.assertEqual(len(store.open_unprocessed()), 3)
        self.assertTrue(g.stopped['reason'].startswith('USAGE_UNKNOWN'))

    def test_input_limit_enforced(self):
        store = BudgetStore()
        g = RunGuard(store, man(dict(PROFILE, inputLimit=9000), 100000, primary=1500), self.OBS)
        self.assertTrue(g.charge(400))
        self.assertFalse(g.charge(200))

    def test_not_runnable_and_bad_inputs(self):
        with self.assertRaises(ValueError):
            RunGuard(BudgetStore(), man(context=30000), self.OBS)
        with self.assertRaises(ValueError):
            RunGuard(BudgetStore(), man(tool=None), self.OBS)
        _, g = self.guard()
        with self.assertRaises(ValueError):
            g.complete(('X', 'P'))
        with self.assertRaises(ValueError):
            g.charge(-5)

    def test_two_checkpoints_get_distinct_ids(self):
        store = BudgetStore()
        a = RunGuard(store, man(quality=100000), self.OBS)
        b = RunGuard(store, man(quality=100000), self.OBS)
        a.charge(99999)
        b.charge(99999)
        self.assertNotEqual(a.stopped['checkpointId'], b.stopped['checkpointId'])


class ExternalSend(unittest.TestCase):
    class Tok:
        id = 'ext'
        external = True
        approved = False

        def count(self, text):
            raise AssertionError('text must not be sent')

    def test_unapproved_external_tokenizer_refused(self):
        with self.assertRaises(PermissionError):
            estimate_tokens('secret', 'ENGLISH', self.Tok())

    def test_approved_or_local_tokenizer_allowed(self):
        class Local:
            id = 'loc'

            def count(self, text):
                return 7
        self.assertEqual(estimate_tokens('x', 'ENGLISH', Local())['tokens'], 7)
        t = self.Tok()
        t.approved = True
        t.count = lambda text: 3
        self.assertEqual(estimate_tokens('x', 'ENGLISH', t)['method'], 'TOKENIZER:ext')


if __name__ == '__main__':
    unittest.main()
