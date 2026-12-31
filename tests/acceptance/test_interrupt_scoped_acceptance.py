"""#344 isolated docs/45 acceptance, using the independent fixture oracle."""
import itertools
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/fixtures'))
from interrupt_acceptance_344 import NOTIFY, edge_notify
from sael.core import interrupt_contract as irq, interrupt_model
from sael.core.interrupt_analysis_adapter import analyze_interrupt_source


class InterruptScopedAcceptance(unittest.TestCase):
    def test_at01_at02_sampled_controls_and_ack_are_independent(self):
        stimuli = [dict(cycle=0, event=0, mask=0, reset=1, clear=0, ack=0),
                   dict(cycle=1, event=1, mask=1, reset=0, clear=0, ack=1)]
        samples = [dict(cycle=0, rawEvent=0, pending=0, mask=0, irq=0, ack=0),
                   dict(cycle=1, rawEvent=1, pending=1, mask=1, irq=0, ack=1)]
        scope = dict(snapshot='S', profile='P', sample_snapshot='S', sample_profile='P')
        self.assertEqual(irq.compare_sampled_trace(NOTIFY, stimuli, samples, **scope)['status'], 'match')
        faulty = [samples[0], dict(samples[1], pending=0)]
        result = irq.compare_sampled_trace(NOTIFY, stimuli, faulty, **scope)
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(result['rows'][1]['comparison']['pending'], 'mismatch')
        missing = [stimuli[0], {k: v for k, v in stimuli[1].items() if k != 'clear'}]
        self.assertEqual(irq.compare_sampled_trace(NOTIFY, missing, samples, **scope)['status'], 'unknown')

    def test_45_AT_01(self):
        for pending, event, previous, mask, clear in itertools.product((0, 1), repeat=5):
            for priority in ('hw_set', 'sw_clear'):
                expected = edge_notify(pending, event, previous, mask, clear, priority)
                got = irq.step(dict(NOTIFY, clearSetPriority=priority), pending, event, previous, mask, clear)
                self.assertEqual(got, expected)

    def test_45_AT_02(self):
        expected = edge_notify(0, 1, 0, 1, 0, 'hw_set')
        faulty = irq.step(dict(NOTIFY, maskStage='pending_gate'), 0, 1, 0, 1)
        self.assertNotEqual(faulty['pending'], expected['pending'])
        findings = irq.check_source(dict(NOTIFY, clearSetPriority=None, sourceAnchorRefs=['ANC-1']))
        hit = next(f for f in findings if f['code'] == 'CLEAR_SET_PRIORITY_UNKNOWN')
        self.assertEqual(hit['sourceAnchorRefs'], ['ANC-1'])

    def test_45_AT_03(self):
        record = dict(kind='InterruptSource', triggerKind='edge', polarity={'state': 'unknown'},
                      domainRef={'state': 'notApplicable'}, pendingRule='set_on_event',
                      maskStage={'state': 'undefined'}, clearRule='w1c', priorityRef={'state': 'unknown'},
                      routeRefs=[])
        states = interrupt_model.undetermined(record)
        self.assertIn('polarity', states['unknown'])
        self.assertIn('maskStage', states['undefined'])
        self.assertIn('domainRef', states['notApplicable'])

    def test_45_AT_04(self):
        subprocess.run(['node', str(ROOT / 'tests/fixtures/interrupt_navigation_344.mjs')], check=True, cwd=ROOT)

    def test_45_AT_05(self):
        source = dict(schemaVersion=1, id='INT-1', kind='InterruptSource', snapshotId='S1', profileId='P1',
                      instancePath=['top'], sourceAnchorRefs=['ANC-1'], lifecycle='draft', triggerKind='edge',
                      polarity='active_high', domainRef={'state': 'unknown'}, pendingRule='set_on_event',
                      maskStage='notify', clearRule='w1c', priorityRef={'state': 'unknown'}, routeRefs=[])
        for snapshot, profile in (('S2', 'P1'), ('S1', 'P2')):
            self.assertEqual(analyze_interrupt_source(source, {}, [], snapshot=snapshot, profile=profile)['status'], 'stale')

    def test_IRQ_D01(self):
        expected = edge_notify(0, 1, 0, 1, 0, 'hw_set')
        self.assertEqual((expected['pending'], expected['irq']), (1, 0))
        self.assertEqual(irq.step(NOTIFY, 0, 1, 0, 1), expected)
        self.assertNotEqual(irq.step(dict(NOTIFY, maskStage='pending_gate'), 0, 1, 0, 1), expected)

    def test_IRQ_D02(self):
        self.assertEqual(irq.step(NOTIFY, 1, 0, 0, 0)['irq'], 1)
        self.assertNotEqual(irq.step(NOTIFY, 1, 0, 0, 1)['irq'], 1)

    def test_IRQ_D03(self):
        self.assertEqual(irq.step(dict(NOTIFY, clearSetPriority=None), 1, 1, 0, 0, clear=1)['pending'], 'unknown')
        self.assertEqual(irq.step(NOTIFY, 1, 1, 0, 0, clear=1)['pending'], 1)

    def test_IRQ_D04(self):
        level = dict(NOTIFY, triggerKind='level')
        self.assertEqual(irq.step(level, 1, 1, 1, 0, clear=1)['pending'], 'unknown')
        self.assertEqual(irq.step(dict(level, levelRenotify='re_pend'), 1, 1, 1, 0, clear=1)['pending'], 1)

    def test_IRQ_D05(self):
        out = irq.step_all(dict(A=NOTIFY, B=NOTIFY), dict(A=1, B=1), dict(A=0, B=0),
                           dict(A=0, B=0), dict(A=0, B=0), clears=dict(A=1))
        self.assertEqual((out['A']['pending'], out['B']['pending']), (0, 1))
        self.assertNotEqual(out['B']['pending'], 0)


if __name__ == '__main__':
    unittest.main()
