from copy import deepcopy
import unittest

from sael.core.clock_reset_bundle_review import review_clock_reset_bundle


def fixture():
    head = dict(snapshotId='S1', profileId='P1', instancePath=['top'], reviewState='candidate')
    anchor = [dict(anchorId='A-1')]
    return [dict(head, id='CD-A', kind='ClockDomain', clockRef='clk_a', edge='rising', clockKind='primary',
                 sourceRef='unknown', frequencyRange='unknown', modeRefs=['func'], stopPolicy='unknown', anchors=anchor),
            dict(head, id='CD-B', kind='ClockDomain', clockRef='clk_b', edge='rising', clockKind='primary',
                 sourceRef='unknown', frequencyRange='unknown', modeRefs=['func'], stopPolicy='unknown', anchors=anchor),
            dict(head, id='CR-1', kind='ClockRelation', a='clk_a', b='clk_b', relation='unknown',
                 phaseConstraint='unknown', mode='func', sourceAnchors=anchor),
            dict(head, id='RD-1', kind='ResetDomain', signalRef='rst_n', polarity='low', assertion='async',
                 deassertion='sync', targetClockRefs=['clk_a'], syncStages=2, minWidth='unknown',
                 releaseCondition='unknown', anchors=anchor),
            dict(head, id='CI-1', kind='CrossingIntent', sourceEndpoint='EP-A', destinationEndpoint='EP-B',
                 transferKind='unknown', syncMethod='unknown', stages='unknown', stabilityWindow='unknown',
                 pulseInterval='unknown', resetRelation='unknown', clockStopPolicy='unknown', anchors=anchor)]


def check(records, **kw):
    args = dict(anchors={'A-1'}, endpoints={'EP-A', 'EP-B'}, instances={('top',)})
    return review_clock_reset_bundle(records, 'S1', 'P1', **dict(args, **kw))


class ClockResetBundleReviewTests(unittest.TestCase):
    def test_scoped_types_do_not_prove_safety(self):
        rows = fixture(); result = check(rows)
        self.assertEqual(result['status'], 'validated', result)
        self.assertEqual(result['safety'], 'unknown')
        self.assertFalse(result['approved'])
        rows[0]['modeRefs'].append('changed')
        self.assertEqual(result['records'][0]['modeRefs'], ['func'])

    def test_version_profile_and_duplicate_rejected(self):
        for key, value in [('snapshotId', 'S2'), ('profileId', 'P2'), ('syncStages', 0)]:
            rows = fixture(); rows[3][key] = value
            self.assertEqual(check(rows)['status'], 'unknown')
        rows = fixture(); rows.append(deepcopy(rows[0]))
        self.assertTrue(any('duplicate id' in str(d) for d in check(rows)['diagnostics']))

    def test_unresolved_references_and_absent_registry(self):
        rows = fixture(); rows[3]['targetClockRefs'] = ['missing']; rows[4]['destinationEndpoint'] = 'EP-X'
        result = check(rows)
        self.assertEqual(result['status'], 'unknown')
        self.assertTrue(result['unresolved'])
        self.assertIn('ENDPOINT_UNRESOLVED', [d['code'] for d in result['diagnostics']])
        self.assertEqual(check(fixture(), anchors=None)['status'], 'unknown')
        self.assertEqual(check(fixture(), instances=set())['status'], 'unknown')
