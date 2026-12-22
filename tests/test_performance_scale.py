import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import performance_scale as ps


class PerformanceScaleTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
