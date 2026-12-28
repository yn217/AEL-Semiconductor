import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from sael.analysis.pulse_sampling_evidence import evaluate_pulse_sampling
from sael.core.clock_reset_analysis_bridge import analyze_clock_reset_records


class PulseSamplingEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.observation = dict(unit='ns', edge='posedge', window=[0, 40],
            pulses=[[1, 5], [10, 15], [20, 26], [38, 43]], targetEdges=[5, 10, 25],
            pulsesComplete=True, edgesComplete=True)
        self.limits = dict(widthMinimum=dict(value=5, unit='ns', sourceAnchors=['W']),
                           intervalMinimum=dict(value=10, unit='ns', sourceAnchors=['I']))

    def test_boundaries_and_stopped_target(self):
        result = evaluate_pulse_sampling(self.observation, self.limits)
        self.assertEqual([r['sampling'] for r in result['pulses']],
                         ['not_observed', 'observed', 'observed', 'unknown'])
        self.assertEqual([r['widthComparison'] for r in result['pulses']],
                         ['below_minimum', 'meets_minimum', 'meets_minimum', 'unknown'])
        self.assertEqual([r['comparison'] for r in result['intervals']],
                         ['below_minimum', 'meets_minimum', 'meets_minimum'])
        self.assertEqual(result['safety'], 'not_proven')

    def test_incomplete_inventory_does_not_establish_absence_or_adjacency(self):
        result = evaluate_pulse_sampling(dict(self.observation, edgesComplete=False, pulsesComplete=False))
        self.assertEqual(result['pulses'][0]['sampling'], 'unknown')
        self.assertEqual(result['pulses'][1]['sampling'], 'observed')
        self.assertTrue(all(r['comparison'] == 'unknown' for r in result['intervals']))
        self.assertTrue(all(r['widthComparison'] == 'unknown' for r in result['pulses']))

    def test_invalid_observations_and_unanchored_limits(self):
        for changes in (dict(targetEdges=[10, 5]), dict(pulses=[[1, 5], [4, 6]]),
                        dict(window=[0, 0]), dict(targetEdges=[40])):
            with self.assertRaises(ValueError):
                evaluate_pulse_sampling(dict(self.observation, **changes))
        with self.assertRaises(ValueError):
            evaluate_pulse_sampling(self.observation, dict(widthMinimum=dict(value=5, unit='ns', sourceAnchors=[])))

    def test_bridge_rejects_wrong_scope_and_endpoint(self):
        record = dict(id='X', kind='CrossingIntent', snapshotId='S', profileId='P', instancePath=['top'],
            reviewState='candidate', sourceEndpoint='a.q', destinationEndpoint='b.d', transferKind='pulse',
            syncMethod='unknown', stages='unknown', stabilityWindow='unknown', pulseInterval='unknown',
            resetRelation='unknown', clockStopPolicy='unknown', anchors=[dict(anchorId='A')])
        source = dict(snapshot='S', profile='P', mode='func', sourceRef='trace', sourceEndpoint='a.q',
            destinationEndpoint='b.d', observation=self.observation, limits=self.limits)
        def analyze(s):
            return analyze_clock_reset_records([record], snapshot='S', profile='P', mode='func',
                                               pulse_observations={'X': s})
        self.assertIn('X', analyze(source)['pulseSamplingEvidence'])
        for changes in (dict(mode='scan'), dict(destinationEndpoint='other')):
            result = analyze(dict(source, **changes))
            self.assertNotIn('X', result['pulseSamplingEvidence'])
            self.assertIn('pulse_observation_scope_or_conflict', [d['code'] for d in result['diagnostics']])


if __name__ == '__main__':
    unittest.main()
