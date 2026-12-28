from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


def clock(ident, ref, modes, path='top'):
    return dict(id=ident, kind='ClockDomain', snapshotId='S', profileId='P', instancePath=[path],
                reviewState='candidate', anchors=[dict(anchorId='A')], clockRef=ref, edge='rising',
                clockKind='unknown', sourceRef='SDC', frequencyRange='unknown', modeRefs=modes, stopPolicy='unknown')


def reset():
    return dict(id='R', kind='ResetDomain', snapshotId='S', profileId='P', instancePath=['top'],
                reviewState='candidate', anchors=[dict(anchorId='A')], signalRef='rst', polarity='low',
                assertion='async', deassertion='sync', targetClockRefs=['b'], syncStages=2,
                minWidth='unknown', releaseCondition='unknown')


class ClockReferenceTest(unittest.TestCase):
    def analyze(self, records):
        return analyze_clock_reset_records(records, snapshot='S', profile='P', mode='func',
            rtl_facts={'R': dict(snapshot='S', profile='P', mode='func', sourceRef='RTL', targetEdge='posedge',
                                 targetClockStates={'b': dict(edge='posedge', edgesSinceRelease=3)})})

    def test_other_mode_cannot_complete_reset(self):
        result = self.analyze([clock('C', 'b', ['scan']), reset()])
        self.assertEqual(result['resets'][0]['completion'], 'unknown')
        self.assertIn('clock_reference_missing_in_mode', [d['code'] for d in result['diagnostics']])

    def test_duplicate_clock_does_not_complete_reset(self):
        result = self.analyze([clock('C1', 'b', ['func']), clock('C2', 'b', ['func'], 'other'), reset()])
        self.assertEqual(result['resets'][0]['completion'], 'unknown')
        self.assertIn('clock_reference_ambiguous', [d['code'] for d in result['diagnostics']])

    def test_rejected_clock_is_not_a_domain(self):
        rejected = dict(clock('C', 'b', ['func']), reviewState='rejected')
        result = self.analyze([rejected, reset()])
        self.assertEqual(result['resets'][0]['completion'], 'unknown')
        self.assertEqual(result['rejected'][0]['id'], 'C')
        current = self.analyze([clock('C', 'b', ['func']), reset()])
        self.assertEqual(current['resets'][0]['completion'], 'complete')

    def test_relation_cannot_link_a_clock_from_another_mode(self):
        relation = dict(id='REL', kind='ClockRelation', snapshotId='S', profileId='P', instancePath=['top'],
                        reviewState='candidate', a='a', b='b', relation='sync', phaseConstraint='unknown',
                        mode='func', sourceAnchors=[dict(anchorId='A')])
        result = self.analyze([clock('C1', 'a', ['func']), clock('C2', 'b', ['scan']), relation])
        self.assertEqual(result['relations'], [])
        self.assertTrue(any(d['code'] == 'clock_reference_missing_in_mode' and d.get('id') == 'REL'
                            for d in result['diagnostics']))


if __name__ == '__main__':
    unittest.main()
