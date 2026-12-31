import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from unit.test_interrupt_contract_model import source
from sael.core.interrupt_analysis_adapter import analyze_interrupt_source


def fact(value, snapshot='S1'):
    return dict(value=value, snapshotId=snapshot, profileId='P1', sourceAnchorRefs=['ANC-2'])


class InterruptAnalysisAdapterTests(unittest.TestCase):
    def test_normalized_mask_and_level_rules(self):
        src = source(maskStage='before_pending', clearRule='renotify')
        out = analyze_interrupt_source(src, {'clearSetPriority': fact('hw_set'), 'resetPending': fact(0)},
                                       [dict(event=1, mask=1, reset=1), dict(event=1, mask=0, clear=1, reset=0)],
                                       snapshot='S1', profile='P1')
        self.assertEqual(out['rules']['maskStage'], 'pending_gate')
        self.assertEqual(out['rules']['levelRenotify'], 're_pend')
        self.assertEqual(out['observations'][0]['observed']['pending'], 0)
        self.assertEqual(out['observations'][1]['observed']['pending'], 1)

    def test_stale_facts_and_unknown_pending_are_not_assumed(self):
        src = source(maskStage='notify', clearRule='w1c')
        out = analyze_interrupt_source(src, {'resetPending': fact(0, 'old')}, [], snapshot='S1', profile='P1')
        self.assertNotIn('resetPending', out['rules'])
        self.assertIn('RESET_PENDING_UNKNOWN', [f['code'] for f in out['findings']])
        self.assertEqual(analyze_interrupt_source(src, {}, [], snapshot='S2', profile='P1')['status'], 'stale')
        out = analyze_interrupt_source(source(pendingRule='unknown_rule'), {}, [], snapshot='S1', profile='P1')
        self.assertEqual(out['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
