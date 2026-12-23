"""Acceptance tests for docs/96 (SYS-96-01..04, SCALE-D01..D07), issue #550.

Expected values are derived from the spec text and tests/contracts oracles, not
from product output. Items whose product feature does not exist yet fail
explicitly (no skip/xfail).
"""
import copy
import json
import shutil
import sys
import tracemalloc
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import exploration_plan as ep
import model_loader
import performance_contract as pc
import performance_summary as ps
import serve
import source_index

CONTRACTS = ROOT / 'tests/contracts'
P0_GOALS_MS = {'initial_display': 1500, 'select_counterpart': 150, 'open_10k_file': 500}


def good(ms):
    return dict(state='success', elapsedMs=ms, correctness=True)


def thirty(values=None):
    return [good(v) for v in (values or range(1, 31))]


class Scale01P0Goals(unittest.TestCase):
    """SCALE-D01: the three P0 goals measured 30 times on one fixture."""

    def test_each_goal_needs_exactly_30_valid_trials(self):
        for name, goal in P0_GOALS_MS.items():
            ok = ps.summarize_trials(thirty([goal] * 30), required_count=30, goal_ms=goal)
            self.assertEqual(ok['verdict'], 'pass', name)
            short = ps.summarize_trials(thirty([1] * 29), required_count=30, goal_ms=goal)
            self.assertEqual(short['verdict'], 'incomplete', name)

    def test_goal_exceeded_fails(self):
        over = ps.summarize_trials(thirty([151] * 30), required_count=30, goal_ms=150)
        self.assertEqual(over['verdict'], 'fail')

    def test_plan_binds_three_goals_to_one_fixture_digest(self):
        plan_for = getattr(ps, 'p0_measurement_plan', None)
        self.assertIsNotNone(plan_for, 'p0_measurement_plan is not implemented')
        plan = plan_for(fixture_digest='sha256:aa')
        self.assertEqual({o['operationId']: o['goalMs'] for o in plan['operations']}, P0_GOALS_MS)
        self.assertEqual({o['repeatCount'] for o in plan['operations']}, {30})
        self.assertEqual(plan['fixtureDigest'], 'sha256:aa')

    def test_plan_rejects_missing_fixture_digest(self):
        plan_for = getattr(ps, 'p0_measurement_plan', None)
        self.assertIsNotNone(plan_for, 'p0_measurement_plan is not implemented')
        with self.assertRaises(ValueError):
            plan_for(fixture_digest='')


class Scale02ColdWarm(unittest.TestCase):
    """SCALE-D02: cold and warm are aggregated separately."""

    def test_modes_are_summarized_separately(self):
        agg = getattr(ps, 'summarize_by_cache_mode', None)
        self.assertIsNotNone(agg, 'summarize_by_cache_mode is not implemented')
        trials = [dict(good(100), cacheMode='cold') for _ in range(30)] + \
                 [dict(good(10), cacheMode='warm') for _ in range(30)]
        result = agg(trials, required_count=30, goal_ms=None)
        self.assertEqual((result['cold']['p95Ms'], result['warm']['p95Ms']), (100, 10))

    def test_missing_or_unknown_mode_is_rejected(self):
        agg = getattr(ps, 'summarize_by_cache_mode', None)
        self.assertIsNotNone(agg, 'summarize_by_cache_mode is not implemented')
        for mode in (None, 'hot'):
            with self.assertRaises(ValueError):
                agg([dict(good(1), cacheMode=mode)], required_count=30, goal_ms=None)


class Scale03NearestRank(unittest.TestCase):
    def test_p95_of_30_is_29th_per_oracle(self):
        oracle = next(c for c in json.loads((CONTRACTS / 'system-integration-oracles.json').read_text('utf8'))['cases']
                      if c['id'] == 'SCALE-D03')
        values = oracle['input']['sortedElapsedMs']
        result = ps.summarize_trials(thirty(values), required_count=30)
        self.assertEqual(result['p95Ms'], oracle['expected']['p95Ms'])
        self.assertEqual(result['p95Ms'], values[28])

    def test_unsorted_input_and_max_outlier(self):
        values = list(range(30, 0, -1))
        self.assertEqual(ps.summarize_trials(thirty(values), required_count=30)['p95Ms'], 29)
        values[0] = 10_000  # the single slowest sample is the 30th, not the p95
        result = ps.summarize_trials(thirty(values), required_count=30)
        self.assertEqual((result['p95Ms'], result['maxMs']), (29, 10_000))

    def test_wrong_rank_is_detected(self):
        self.assertNotEqual(ps.summarize_trials(thirty(), required_count=30)['p95Ms'], 30)
        self.assertNotEqual(ps.summarize_trials(thirty(), required_count=30)['p95Ms'], 28)


class Scale04Timeouts(unittest.TestCase):
    def test_timeout_is_counted_and_blocks_verdict(self):
        trials = thirty([1] * 29) + [dict(state='timeout')]
        result = ps.summarize_trials(trials, required_count=30, goal_ms=150)
        self.assertEqual(result['counts']['timeout'], 1)
        self.assertEqual(result['verdict'], 'incomplete')
        self.assertNotEqual(result['verdict'], 'pass')

    def test_failed_and_interrupted_never_pass(self):
        for state in ('failed', 'interrupted'):
            result = ps.summarize_trials(thirty([1] * 29) + [dict(state=state)], required_count=30, goal_ms=150)
            self.assertEqual((result['counts'][state], result['verdict']), (1, 'incomplete'))

    def test_timeout_is_not_replaced_by_fast_samples(self):
        result = ps.summarize_trials([dict(state='timeout')] + thirty([1] * 30)[:29], required_count=30, goal_ms=150)
        self.assertEqual(result['samples'], 30)
        self.assertEqual(result['counts']['success'], 29)

    def test_normal_run_has_zero_timeouts(self):
        result = ps.summarize_trials(thirty(), required_count=30)
        self.assertEqual((result['counts']['timeout'], result['counts']['failed']), (0, 0))

    def test_extra_trials_rejected(self):
        with self.assertRaises(ValueError):
            ps.summarize_trials(thirty() + [good(1)], required_count=30)


class Scale05LazyEnumeration(unittest.TestCase):
    """SCALE-D05 / SYS-96-01: 1,000,000 candidates are never materialized."""
    TOTAL = 1_000_000

    def test_first_pages_produce_only_what_was_requested(self):
        plan = dict(id='PLAN-1', revision=1)
        produced = []

        def produce(ordinal):
            produced.append(ordinal)
            return ordinal

        tracemalloc.start()
        try:
            cursor = ep.new_cursor('PLAN-1', 1)
            for _ in range(3):
                items, cursor = ep.page(plan, cursor, self.TOTAL, produce, size=100)
                self.assertEqual(len(items), 100)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(produced, list(range(300)))
        self.assertEqual(cursor['nextOrdinal'], '300')
        self.assertFalse(cursor['exhausted'])
        self.assertLess(peak, 5_000_000)  # a full expansion of 1e6 items would need far more

    def test_last_page_reaches_the_total_without_scanning_earlier_ordinals(self):
        plan = dict(id='PLAN-1', revision=1)
        seen = []
        cursor = dict(ep.new_cursor('PLAN-1', 1), nextOrdinal=str(self.TOTAL - 5))
        items, cursor = ep.page(plan, cursor, self.TOTAL, lambda o: seen.append(o) or o, size=100)
        self.assertEqual(seen, list(range(self.TOTAL - 5, self.TOTAL)))
        self.assertTrue(cursor['exhausted'])
        self.assertEqual(ep.progress(self.TOTAL, self.TOTAL)['rate'], 1.0)

    def test_oversized_page_and_early_exhaustion_rejected(self):
        plan = dict(id='PLAN-1', revision=1)
        cursor = ep.new_cursor('PLAN-1', 1)
        with self.assertRaises(ValueError):
            ep.page(plan, cursor, self.TOTAL, lambda o: o, size=self.TOTAL)
        with self.assertRaises(ValueError):
            ep.page(plan, dict(cursor, exhausted=True), self.TOTAL, lambda o: o)

    def test_stress_result_is_not_claimed_before_measurement(self):
        # No recorded 1e6 measurement exists, so the achievement must read as unconfirmed.
        result = ps.summarize_trials([], required_count=30, goal_ms=1000)
        self.assertEqual(result['verdict'], 'not_measured')


class Scale06IncrementalVsFull(unittest.TestCase):
    @staticmethod
    def judgement(model):
        return (model.snapshot_id, model.resolved, model.diagnostics, model.valid_traces)

    def edited_project(self, tmp):
        project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
        path = project / '.sael/traces/TR-RTL-003-A.json'
        before = model_loader.load(project)
        record = json.loads(path.read_text('utf8'))
        record['rationale'] = 'incremental edit'
        path.write_text(json.dumps(record), 'utf8')
        return project, before

    def test_incremental_matches_full_reindex(self):
        with TemporaryDirectory() as tmp:
            project, before = self.edited_project(tmp)
            incremental = model_loader.load(project, previous=before)
            full = model_loader.load(project, full=True)
            self.assertNotEqual(before.snapshot_id, incremental.snapshot_id)
            self.assertEqual(self.judgement(incremental), self.judgement(full))

    def test_stale_previous_without_reload_differs_from_full(self):
        with TemporaryDirectory() as tmp:
            project, before = self.edited_project(tmp)
            full = model_loader.load(project, full=True)
            self.assertNotEqual(self.judgement(before), self.judgement(full))

    def test_source_change_invalidates_anchor_in_both_modes(self):
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            before = model_loader.load(project)
            source = project / 'rtl/sync_fifo.sv'
            source.write_bytes(source.read_bytes().replace(b'!full', b' full'))
            incremental = model_loader.load(project, previous=before)
            full = model_loader.load(project, full=True)
            self.assertEqual(self.judgement(incremental), self.judgement(full))
            self.assertIn('ANC-RTL-WR-ACCEPT', before.resolved)
            self.assertNotIn('ANC-RTL-WR-ACCEPT', incremental.resolved)


class Scale07Unmeasured(unittest.TestCase):
    def test_no_trials_is_not_measured(self):
        result = ps.summarize_trials([], required_count=30, goal_ms=1500)
        self.assertEqual((result['verdict'], result['p95Ms']), ('not_measured', None))

    def test_unverified_success_is_not_a_pass(self):
        result = ps.summarize_trials([dict(state='success', elapsedMs=1)] * 30, required_count=30, goal_ms=150)
        self.assertEqual(result['counts']['unverified'], 30)
        self.assertEqual(result['verdict'], 'incomplete')

    def test_contract_cases_stay_not_run_until_executed(self):
        cases = json.loads((CONTRACTS / 'system-integration-detail-cases.json').read_text('utf8'))['cases']
        scale = [c for c in cases if c['id'].startswith('SCALE-D')]
        self.assertEqual(len(scale), 7)
        self.assertEqual({c['status'] for c in scale}, {'not_run'})


class Sys96Isolation(unittest.TestCase):
    """SYS-96-02: records of another snapshot/profile are not mixed."""
    BASE = dict(schemaVersion=1, revision=1, lifecycle='draft', owner='t', profileId='P1',
                baseSnapshotId='S1', instancePath=['top'], sourceAnchorRefs=['A1'])
    Q = {'state': 'known', 'value': '1'}
    METRIC = dict(BASE, id='M1', title='bw', kind='Metric', metricKind='bandwidth', unit='GB/s',
                  eventStart='a', eventEnd='b', aggregation='mean', limit=Q, comparison='ge', scope='port')
    MEAS = dict(BASE, id='X1', title='x', kind='Measurement', metricRef='M1', sampleCount='1',
                value=Q, distribution=None, provenance='executionEvidence')

    def check(self, *records, profile='P1', snapshot='S1'):
        return {k: v['status'] for k, v in pc.check_records(copy.deepcopy(list(records)), profile, snapshot).items()}

    def test_same_snapshot_and_profile_is_valid(self):
        self.assertEqual(self.check(self.METRIC, self.MEAS), {'M1': 'valid', 'X1': 'valid'})

    def test_other_snapshot_or_profile_is_stale(self):
        for kwargs in (dict(snapshot='S2'), dict(profile='P2')):
            self.assertEqual(set(self.check(self.METRIC, self.MEAS, **kwargs).values()), {'stale'})

    def test_measurement_cannot_use_metric_from_other_snapshot(self):
        stale_metric = dict(self.METRIC, baseSnapshotId='S0')
        result = self.check(stale_metric, self.MEAS)
        self.assertEqual(result['M1'], 'stale')
        self.assertEqual(result['X1'], 'unjudged')

    def test_cursor_of_other_plan_revision_is_rejected(self):
        cursor = ep.new_cursor('PLAN-1', 1)
        with self.assertRaises(ValueError):
            ep.page(dict(id='PLAN-1', revision=2), cursor, 10, lambda o: o)
        with self.assertRaises(ValueError):
            ep.page(dict(id='PLAN-2', revision=1), cursor, 10, lambda o: o)
        items, _ = ep.page(dict(id='PLAN-1', revision=1), cursor, 10, lambda o: o)
        self.assertEqual(len(items), 10)


class Sys96FailureKeepsCanonical(unittest.TestCase):
    """SYS-96-03: cancel/failure is explicit and leaves originals untouched."""

    @staticmethod
    def tree_bytes(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file()}

    def test_canceled_load_raises_and_keeps_sources(self):
        import threading
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            before = self.tree_bytes(project)
            event = threading.Event()
            event.set()
            with self.assertRaises(source_index.IndexCancelled):
                model_loader.load(project, full=True, cancel_event=event)
            self.assertEqual(self.tree_bytes(project), before)

    def test_normal_load_does_not_modify_canonical_files(self):
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            before = self.tree_bytes(project)
            model = model_loader.load(project, full=True)
            self.assertFalse(model.fatal)
            self.assertEqual(self.tree_bytes(project), before)

    def test_incomplete_run_is_reported_not_passed(self):
        result = ps.summarize_trials(thirty([1] * 20) + [dict(state='interrupted')] * 10,
                                     required_count=30, goal_ms=150)
        self.assertEqual((result['counts']['interrupted'], result['verdict']), (10, 'incomplete'))


class Sys96OracleAndEvidence(unittest.TestCase):
    """SYS-96-04: independent oracle, unexecuted is not a pass."""

    def test_oracle_file_is_independent_of_summary_implementation(self):
        oracles = json.loads((CONTRACTS / 'system-integration-oracles.json').read_text('utf8'))['cases']
        scale = [c for c in oracles if c['id'].startswith('SCALE-')]
        self.assertTrue(scale)
        for case in scale:
            values = case['input']['sortedElapsedMs']
            rank = -(-len(values) * 95 // 100) - 1  # ceil(0.95*n)-th, computed here independently
            self.assertEqual(case['expected']['p95Ms'], values[rank])

    def test_not_run_cases_do_not_count_as_pass(self):
        cases = json.loads((CONTRACTS / 'system-integration-detail-cases.json').read_text('utf8'))['cases']
        self.assertFalse([c['id'] for c in cases if c['id'].startswith('SCALE-D') and c['status'] == 'pass'])

    def test_execution_evidence_report_is_stored(self):
        report = ROOT / 'evidence/core/performance-scale-p0.json'
        self.assertTrue(report.is_file(), 'no stored 30-run P0 execution evidence (evidence/core/performance-scale-p0.json)')
        data = json.loads(report.read_text('utf8'))
        self.assertTrue(data['fixtureDigest'].startswith('sha256:'))
        self.assertIn('python -B tools/p0_core_evidence.py', data['reproduce'])
        raw = data['coreLoad']['rawTrials']
        for mode in ('cold', 'warm'):
            trials = [t for t in raw if t['cacheMode'] == mode]
            self.assertEqual(len(trials), 30, mode)
            self.assertEqual(data['coreLoad']['summary'][mode],
                             ps.summarize_trials(trials, required_count=30), mode)
        # browser P0 goals were not measured, so they must not read as achieved
        self.assertEqual({g['operationId']: g['verdict'] for g in data['p0Goals']},
                         dict.fromkeys(P0_GOALS_MS, 'not_measured'))

    def test_report_with_missing_trials_would_not_pass(self):
        trials = [dict(good(1), cacheMode='cold') for _ in range(29)]
        self.assertEqual(ps.summarize_by_cache_mode(trials, required_count=30)['cold']['verdict'], 'incomplete')


if __name__ == '__main__':
    unittest.main()
