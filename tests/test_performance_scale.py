import subprocess
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from performance_scale import build_measurement, group_by_condition
import performance_scale as ps


def ok(n=30):
    return [dict(state='success', elapsedMs=i, correctness=True) for i in range(1, n + 1)]


class PerformanceScaleTests(unittest.TestCase):
    def build(self, trials=None, **kw):
        args = dict(warmup_count=3, cache_clear_method='restart browser profile', goal_ms=29)
        args.update(kw)
        return build_measurement('selection', 'warm', ok() if trials is None else trials, **args)

    def test_normal_record(self):
        r = self.build(environment=dict(os='Windows 10'))
        self.assertEqual(r['summary']['p95Ms'], 29)
        self.assertEqual((r['summary']['p50Ms'], r['summary']['maxMs']), (15, 30))
        self.assertEqual((r['summary']['verdict'], r['failedCount']), ('pass', 0))
        self.assertEqual(len(r['rawTrials']), 30)
        self.assertEqual((r['warmupCount'], r['endEvent']), (3, 'opposite_highlight_for_correct_token'))

    def test_failures_not_hidden(self):
        r = self.build(ok(29) + [dict(state='timeout')])
        self.assertEqual((r['failedCount'], r['summary']['verdict']), (1, 'incomplete'))
        self.assertEqual(len(r['rawTrials']), 30)

    def test_fewer_than_30_incomplete_and_empty_not_measured(self):
        self.assertEqual(self.build(ok(10))['summary']['verdict'], 'incomplete')
        self.assertEqual(self.build([])['summary']['verdict'], 'not_measured')

    def test_missing_environment_flagged(self):
        self.assertFalse(self.build()['environmentRecorded'])

    def test_requires_warmup_and_cache_clear(self):
        for kw in (dict(warmup_count=None), dict(warmup_count=-1), dict(cache_clear_method=' ')):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.build(**kw)

    def test_rejects_mixed_modes_and_unknown_inputs(self):
        with self.assertRaises(ValueError):
            self.build(ok(2) + [dict(state='success', elapsedMs=1, correctness=True, mode='cold')])
        with self.assertRaises(ValueError):
            build_measurement('bogus', 'warm', [], warmup_count=0, cache_clear_method='x')
        with self.assertRaises(ValueError):
            build_measurement('open', 'hot', [], warmup_count=0, cache_clear_method='x')

    def test_group_keeps_cold_warm_separate(self):
        cold = build_measurement('open', 'cold', ok(), warmup_count=0, cache_clear_method='drop cache')
        warm = build_measurement('open', 'warm', ok(), warmup_count=3, cache_clear_method='none')
        self.assertEqual(len(group_by_condition([cold, warm])), 2)
        with self.assertRaises(ValueError):
            group_by_condition([cold, cold])



class PerformanceScaleLimitTests(unittest.TestCase):
    def test_transfer_bounds(self):
        self.assertTrue(ps.check_transfer(dict(kind='file_range', startLine=1, endLine=100))['allowed'])
        self.assertEqual(ps.check_transfer(dict(kind='file_range', startLine=1, endLine=10**6))['diagnostic'], 'range_too_large')
        self.assertEqual(ps.check_transfer(dict(kind='file_range', startLine=5, endLine=1))['diagnostic'], 'invalid_range')
        self.assertEqual(ps.check_transfer(dict(kind='combinations'))['diagnostic'], 'page_limit_required')
        self.assertFalse(ps.check_transfer(dict(kind='all_rtl'))['allowed'])

    def test_lazy_pages_cover_product_without_overlap(self):
        radices, cursor, seen = [3, 4, 5], 0, []
        while cursor is not None:
            page = ps.combination_page(radices, cursor, 7)
            seen += page['items']
            cursor = page['nextCursor']
        self.assertEqual(len(seen), 60)
        self.assertEqual(len(set(seen)), 60)
        self.assertEqual(seen[-1], (2, 3, 4))
        with self.assertRaises(ValueError):
            ps.combination_page(radices, 61, 5)
        with self.assertRaises(ValueError):
            ps.combination_page(radices, 0, 10**6)

    def test_million_candidates_stress_pages_only(self):
        self.assertEqual(ps.product_size([100, 100, 100]), 10**6)
        page = ps.combination_page([100, 100, 100], 999_990, 1000)
        self.assertEqual(len(page['items']), 10)
        self.assertIsNone(page['nextCursor'])
        count, biggest = ps.stress_count(lambda: iter(range(10**6)))
        self.assertEqual((count, biggest), (10**6, ps.MAX_PAGE_ITEMS))

    def test_budget_unknown_until_determined(self):
        self.assertEqual(ps.resource_decision(dict(limit=None), 5)['state'], 'unknown')
        self.assertEqual(ps.resource_decision(dict(limit=10), None)['state'], 'unknown')
        self.assertEqual(ps.resource_decision(dict(limit=10), 11)['state'], 'limit_reached')
        self.assertEqual(ps.resource_decision(dict(limit=10), 10)['state'], 'within_limit')

    def test_limit_keeps_old_snapshot(self):
        hit = ps.apply_limit('old', 'new', True)
        self.assertEqual((hit['active'], hit['partial'], hit['diagnostic']), ('old', True, 'limit_reached'))
        ok = ps.apply_limit('old', 'new', False)
        self.assertEqual((ok['active'], ok['partial']), ('new', False))

    def test_incremental_must_match_full_reindex(self):
        full = dict(a='1', b='2')
        self.assertTrue(ps.incremental_index_check(dict(b='2', a='1'), full)['performanceEvaluable'])
        bad = ps.incremental_index_check(dict(a='1'), full)
        self.assertFalse(bad['performanceEvaluable'])
        self.assertEqual(bad['diagnostic'], 'incremental_mismatch')

    def test_mixed_snapshot_profile_cache_rejected(self):
        base = dict(snapshotId='s', profileId='p', cacheMode='cold')
        self.assertTrue(ps.check_measurement_set([base, dict(base)])['ok'])
        for key, code in (('snapshotId', 'snapshot_mismatch'), ('profileId', 'profile_mismatch'),
                          ('cacheMode', 'cache_mode_mixed')):
            self.assertEqual(ps.check_measurement_set([base, dict(base, **{key: 'x'})])['diagnostic'], code)


class PerformanceScaleNodeTests(unittest.TestCase):
    def test_node_contract_tests(self):
        r = subprocess.run(['node', '--test', 'tests/performance_scale.test.mjs'], cwd=ROOT,
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, (r.stdout or '') + (r.stderr or ''))


if __name__ == '__main__':
    unittest.main()
