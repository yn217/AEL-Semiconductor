"""Boundary cases for docs/88 quality evaluation and independent gold review."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_quality_regression as quality


class QualityBoundaries(unittest.TestCase):
    def test_overlapping_alternatives_use_one_to_one_matching(self):
        gold = [dict(id='C', required=[dict(id='A', role='r', alternatives=['B']),
                                       dict(id='B', role='r')])]
        result = [dict(caseId='C', status='ok', canonicalChanged=False,
                       candidates=[dict(anchor='B', role='r'), dict(anchor='A', role='r')])]
        self.assertEqual(quality.score(gold, result, [])['metrics']['roleRecall']['value'], 1)
        result[0]['candidates'].pop()
        self.assertEqual(quality.score(gold, result, [])['metrics']['roleRecall']['value'], 0.5)

    def test_missing_results_cannot_pass_safety_gate(self):
        gold = [dict(id='C', required=[])]
        self.assertEqual(quality.score(gold, [], [])['gates']['nonexistentIdApprovableZero'], 'unknown')

    def test_gold_approval_needs_independent_bound_review(self):
        scenario = dict(id='S', authorRef='A', specDigest='D')
        review = dict(decision='approved', actorType='human', reviewerRef='B', specDigest='D')
        self.assertEqual(quality.scenario_candidate_status(dict(scenario, independentApproval=review))['gold'], 'approved')
        for bad in (True, dict(review, reviewerRef='A'), dict(review, specDigest='old'), dict(review, actorType='model')):
            self.assertEqual(quality.scenario_candidate_status(dict(scenario, independentApproval=bad))['gold'], 'candidate')

    def test_baseline_scope_and_fixture_identity(self):
        base = dict(inputDigest='D', profileId='P', goldDigest='G', recall=0.5)
        self.assertEqual(quality.compare_baseline(base, dict(base, recall=1))['recallDelta'], 0.5)
        with self.assertRaises(ValueError):
            quality.compare_baseline(base, dict(base, profileId='Q'))
        with self.assertRaises(ValueError):
            quality.pair_fixtures([dict(id='X', kind='fault'), dict(id='X', kind='control')])

    def test_baseline_separates_new_and_resolved_false_alarms(self):
        base = dict(inputDigest='D', goldDigest='G', falseAlarmIds=['A', 'B'])
        result = quality.compare_baseline(base, dict(base, falseAlarmIds=['B', 'C']))
        self.assertEqual(result['newFalseAlarmIds'], ['C'])
        self.assertEqual(result['improvedFalseAlarmIds'], ['A'])
        with self.assertRaises(ValueError):
            quality.compare_baseline(base, dict(inputDigest='D', goldDigest='G'))

    def test_repeated_trials_keep_missing_and_reject_mixed_versions(self):
        pin = dict(inputDigest='I', goldDigest='G', snapshotId='S', profileId='P', modelVersion='M',
                   templateDigest='T', retrievalDigest='R', policyDigest='Y')
        runs = [dict(pin, trialId='1', executed=True, metrics={'recall': 0.5}),
                dict(pin, trialId='2', executed=True, metrics={'recall': 1.0}),
                dict(pin, trialId='3', executed=False)]
        result = quality.summarize_trials(runs, 4)
        self.assertEqual((result['measured'], result['unmeasured']), (2, 2))
        self.assertEqual(result['distributions']['recall']['median'], 0.75)
        with self.assertRaises(ValueError):
            quality.summarize_trials([runs[0], dict(runs[1], modelVersion='other')], 2)
