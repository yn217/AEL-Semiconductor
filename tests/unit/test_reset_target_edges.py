from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import clock_reset_domain as cdc


class ResetTargetEdgeTests(unittest.TestCase):
    def setUp(self):
        self.reset = dict(syncStages=3, targetClockRefs=['a', 'b'], targetEdge='posedge',
                          targetClockStates={'a': dict(edge='posedge', edgesSinceRelease=3),
                                             'b': dict(edge='posedge', edgesSinceRelease=2)})

    def test_completion_requires_each_target_edge(self):
        result = cdc.check_reset_deassert(self.reset)
        self.assertEqual(result['completion'], 'pending')
        self.assertEqual(result['targets'], {'a': 'complete', 'b': 'pending'})
        self.reset['targetClockStates']['b']['edgesSinceRelease'] = 3
        self.assertEqual(cdc.check_reset_deassert(self.reset)['completion'], 'complete')

    def test_wrong_edge_or_missing_target_is_unknown(self):
        self.reset['targetClockStates']['b']['edge'] = 'negedge'
        self.assertEqual(cdc.check_reset_deassert(self.reset)['completion'], 'unknown')
        del self.reset['targetClockStates']['b']
        self.assertEqual(cdc.check_reset_deassert(self.reset)['targets']['b'], 'unknown')
