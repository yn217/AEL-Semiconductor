from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import interrupt_contract as irq


class InterruptTraceTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(triggerKind='edge', polarity='high', maskStage='notify_gate',
                         clearSetPriority='hw_set', resetPending=0, ackIsClear=True)

    def test_missing_controls_and_independent_ack_remain_unknown(self):
        spec = dict(self.spec)
        del spec['ackIsClear']
        rows = irq.trace_view(spec, [dict(event=0, mask=0),
                                     dict(event=0, mask=0, reset=1, clear=0, ack=1),
                                     dict(event=1, mask=0, reset=0)])
        self.assertEqual(rows[0]['observed']['pending'], 'unknown')
        self.assertEqual(rows[1]['observed']['ack'], 1)
        self.assertEqual(rows[2]['observed']['pending'], 'unknown')
        self.assertEqual(rows[2]['observed']['ack'], 'unknown')

    def test_first_edge_requires_history_and_reset_reestablishes_state(self):
        rows = irq.trace_view(self.spec, [dict(event=1, mask=0, clear=0, reset=0), dict(event=0, mask=0, reset=1),
                                          dict(event=1, mask=1, clear=1, reset=0)])
        self.assertEqual(rows[0]['observed']['pending'], 'unknown')
        self.assertEqual(rows[1]['observed']['pending'], 0)
        self.assertEqual(rows[2]['observed'], dict(rawEvent=1, mask=1, ack=1, pending=1, irq=0))

    def test_explicit_previous_event_and_ack_are_compared(self):
        rows = irq.trace_view(self.spec, [dict(event=1, prevEvent=0, mask=0, clear=0, reset=0,
                                               expected=dict(rawEvent=1, mask=0, ack=1, pending=1, irq=1))])
        self.assertEqual(rows[0]['comparison']['ack'], 'mismatch')
        self.assertEqual(rows[0]['comparison']['pending'], 'match')

    def test_sampled_trace_is_separate_and_missing_samples_are_unknown(self):
        stimuli = [dict(cycle=0, event=0, mask=0, reset=1, clear=0), dict(cycle=1, event=1, mask=0, clear=0, reset=0)]
        samples = [dict(cycle=0, rawEvent=0, pending=0, mask=0, irq=0, ack=0),
                   dict(cycle=1, rawEvent=1, pending=1, mask=0, irq=1, ack=0)]
        scope = dict(snapshot="S", profile="P", sample_snapshot="S", sample_profile="P")
        self.assertEqual(irq.compare_sampled_trace(self.spec, stimuli, samples, **scope)['status'], 'match')
        samples[1]['irq'] = 0
        self.assertEqual(irq.compare_sampled_trace(self.spec, stimuli, samples, **scope)['status'], 'mismatch')
        self.assertEqual(irq.compare_sampled_trace(self.spec, stimuli, samples[:1], **scope)['status'], 'unknown')
        self.assertEqual(irq.compare_sampled_trace(self.spec, stimuli, samples,
                         **dict(scope, sample_profile="other"))['status'], 'stale')
        with self.assertRaises(ValueError):
            irq.compare_sampled_trace(self.spec, stimuli, samples + samples[:1], **scope)

    def test_arbitration_requires_explicit_priority_and_independent_samples(self):
        stimuli = {name: [dict(cycle=0, event=0, mask=0, reset=1, clear=0),
                          dict(cycle=1, event=1, mask=0, clear=0, reset=0)]
                   for name in ("a", "b")}
        source_samples = {name: [dict(cycle=0, rawEvent=0, pending=0, mask=0, irq=0, ack=0),
                                  dict(cycle=1, rawEvent=1, pending=1, mask=0, irq=1, ack=0)]
                          for name in stimuli}
        samples = dict(sources=source_samples, winners=[dict(cycle=0, winner=None), dict(cycle=1, winner="b")])
        scope = dict(snapshot="S", profile="P", sample_snapshot="S", sample_profile="P")
        specs = {name: self.spec for name in stimuli}
        self.assertEqual(irq.compare_arbitration_trace(specs, stimuli, samples, ["b", "a"], **scope)["status"], "match")
        self.assertEqual(irq.compare_arbitration_trace(specs, stimuli, samples, None, **scope)["status"], "unknown")
        self.assertEqual(irq.compare_arbitration_trace(specs, stimuli, samples, ["a", "b"], **scope)["status"], "mismatch")
        self.assertEqual(irq.arbitrate({"a": 2})["status"], "unknown")
