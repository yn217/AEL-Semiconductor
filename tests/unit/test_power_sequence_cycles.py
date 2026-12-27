from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power_order as power


class SequenceCycleTests(unittest.TestCase):
    def test_contradictory_rules_report_cycle_even_without_observed_events(self):
        result = power.check_sequence([], dict(before=[('save', 'off'), ('off', 'save')]))
        self.assertEqual(result['findings'][0]['code'], 'ORDER_CYCLE')
        self.assertEqual(set(result['findings'][0]['cycle']), {'save', 'off'})

    def test_repeated_event_needs_explicit_occurrence_identity(self):
        result = power.check_sequence([dict(id='save'), dict(id='off'), dict(id='save')],
                                      dict(before=[('save', 'off')]))
        self.assertEqual(result['findings'][0]['code'], 'EVENT_OCCURRENCE_UNKNOWN')
