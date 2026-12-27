from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import interrupt_contract as irq


class InterruptTraceTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(triggerKind='edge', polarity='high', maskStage='notify_gate',
                         clearSetPriority='hw_set', resetPending=0)

    def test_first_edge_requires_history_and_reset_reestablishes_state(self):
        rows = irq.trace_view(self.spec, [dict(event=1, mask=0), dict(event=0, mask=0, reset=1),
                                          dict(event=1, mask=1, clear=1)])
        self.assertEqual(rows[0]['observed']['pending'], 'unknown')
        self.assertEqual(rows[1]['observed']['pending'], 0)
        self.assertEqual(rows[2]['observed'], dict(rawEvent=1, mask=1, ack=1, pending=1, irq=0))

    def test_explicit_previous_event_and_ack_are_compared(self):
        rows = irq.trace_view(self.spec, [dict(event=1, prevEvent=0, mask=0, clear=0,
                                               expected=dict(rawEvent=1, mask=0, ack=1, pending=1, irq=1))])
        self.assertEqual(rows[0]['comparison']['ack'], 'mismatch')
        self.assertEqual(rows[0]['comparison']['pending'], 'match')
