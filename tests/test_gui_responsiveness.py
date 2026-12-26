import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gui_responsiveness as g


def good(ms, **extra):
    return dict(state='success', elapsedMs=ms, correctness=True, **extra)


class GuiResponsivenessTest(unittest.TestCase):
    def test_pass_fail_and_incomplete(self):
        ok = g.evaluate_operation('selection_highlight', 'warm', 'local', [good(100)] * 30)
        self.assertEqual(ok['verdict'], 'pass')
        self.assertEqual(ok['goalStatus'], 'candidate_unmeasured')
        slow = g.evaluate_operation('selection_highlight', 'warm', 'local', [good(300)] * 30)
        self.assertEqual(slow['verdict'], 'fail')
        few = g.evaluate_operation('selection_highlight', 'warm', 'local', [good(1)] * 29)
        self.assertEqual(few['verdict'], 'incomplete')

    def test_modes_not_mixed_and_unknown_rejected(self):
        with self.assertRaises(ValueError):
            g.evaluate_operation('selection_highlight', 'warm', 'local', [good(1, mode='cold')])
        with self.assertRaises(ValueError):
            g.evaluate_operation('selection_highlight', 'warm', 'local', [good(1, locality='remote')])
        with self.assertRaises(ValueError):
            g.evaluate_operation('nope', 'warm', 'local', [])

    def test_stale_response_rejected(self):
        cur = dict(targetId='cell-2', snapshot='s1', permissionEpoch=3)
        self.assertTrue(g.accept_response(dict(cur), cur)['accepted'])
        self.assertEqual(g.accept_response(dict(cur, targetId='cell-1'), cur)['reason'], 'stale_targetId')
        self.assertEqual(g.accept_response(dict(cur, snapshot='s0'), cur)['reason'], 'stale_snapshot')
        self.assertEqual(g.accept_response(dict(cur, permissionEpoch=2), cur)['reason'], 'stale_permissionEpoch')
        self.assertFalse(g.accept_response(dict(targetId='cell-2'), cur)['accepted'])

    def test_cache_key(self):
        base = dict(project='p', snapshot='s', profile='f', instance='i', analysisVersion='1', range='0-9', permission='r')
        self.assertEqual(g.cache_key(**base), g.cache_key(**base))
        for name in base:
            self.assertNotEqual(g.cache_key(**base), g.cache_key(**dict(base, **{name: 'x'})))
        with self.assertRaises(ValueError):
            g.cache_key(**{k: v for k, v in base.items() if k != 'permission'})
        with self.assertRaises(ValueError):
            g.cache_key(**base, extra=1)

    def test_approximate_count_not_gate(self):
        self.assertFalse(g.usable_for_gate(dict(exact=True, value=-1)))
        self.assertTrue(g.usable_for_gate(dict(exact=True, value=3060000)))
        self.assertFalse(g.usable_for_gate(dict(exact=False, value=3060000)))
        self.assertFalse(g.usable_for_gate(dict(value=1)))

    def test_degrade_never_passes_or_zeroes(self):
        out = g.degrade(dict(status='pass', count=0), limit_reached=True, unanalyzed_ranges=['10-20'])
        self.assertEqual(out['status'], 'incomplete')
        self.assertIsNone(out['count'])
        self.assertEqual(out['unanalyzedRanges'], ['10-20'])
        with self.assertRaises(ValueError):
            g.degrade(dict(status='pass'), limit_reached=True)
        self.assertEqual(g.degrade(dict(status='pass'), limit_reached=False)['status'], 'pass')


if __name__ == '__main__':
    unittest.main()
