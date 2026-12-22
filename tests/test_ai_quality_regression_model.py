"""#528: docs/88 7.1 GoldSet/Experiment candidate contract."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader as ml

D = 'sha256:' + 'a' * 64


def gold(**kw):
    case = dict(id='C1', targetKey='fifo/full', authorRef='author-1', sourceRefs=['spec#3'], label='defined',
                normalControl=False, requiredAnchors=[dict(anchorRef='ANC-1', role='condition', expectation='full when count==DEPTH')],
                alternatives=[['ANC-2', 'ANC-3']], forbiddenCandidates=['ANC-9'], faultInjection=None, disagreements=[])
    base = dict(kind='GoldSet', id='G1', version='1', snapshotId='S1', profileId='P1', cases=[case],
                reviewerRefs=['rev-1'], digest=D, split='evaluation')
    return dict(base, **kw)


def exp(**kw):
    base = dict(kind='Experiment', id='E1', goldDigest=D, baselineKind='A', modelVersion='m1', templateDigest=D,
                retrievalDigest=D, policyDigest=D, limits={'maxCalls': 50}, repeatCount=3)
    return dict(base, **kw)


class T(unittest.TestCase):
    def test_valid(self):
        ml.validate_ai_quality(gold())
        ml.validate_ai_quality(exp(seed=1, temperature=0.0))

    def test_missing_and_bad_fields(self):
        g = gold(); del g['split']
        for bad in (g, gold(split='dev'), exp(baselineKind='E'), exp(repeatCount=0), exp(goldDigest='x'), {'kind': 'X'}):
            with self.assertRaises(ValueError):
                ml.validate_ai_quality(bad)

    def test_case_rules(self):
        g = gold(); g['cases'][0]['authorRef'] = 'rev-1'
        with self.assertRaises(ValueError): ml.validate_ai_quality(g)
        g = gold(); g['cases'][0]['forbiddenCandidates'] = ['ANC-1']
        with self.assertRaises(ValueError): ml.validate_ai_quality(g)
        g = gold(); g['cases'].append(copy.deepcopy(g['cases'][0]))
        with self.assertRaises(ValueError): ml.validate_ai_quality(g)
        g = gold(); g['cases'][0]['label'] = 'undefined'; g['cases'][0]['requiredAnchors'] = []
        ml.validate_ai_quality(g)
        g = gold(); g['cases'][0]['label'] = 'defined'; g['cases'][0]['requiredAnchors'] = []
        with self.assertRaises(ValueError): ml.validate_ai_quality(g)

    def test_split(self):
        dev = gold(id='G0', split='development', digest='sha256:' + 'b' * 64)
        dev['cases'][0]['targetKey'] = 'fifo/empty'
        ml.check_gold_split(dev, gold())
        dev['cases'][0]['targetKey'] = 'fifo/full'
        with self.assertRaises(ValueError): ml.check_gold_split(dev, gold())
        with self.assertRaises(ValueError): ml.check_gold_split(gold(), gold())

    def test_leak(self):
        g = gold()
        self.assertEqual(ml.gold_context_leaks(g, ['spec#3', 'ANC-9']), ['ANC-9'])
        self.assertEqual(ml.gold_context_leaks(g, ['x ' + D]), ['x ' + D])
        self.assertEqual(ml.gold_context_leaks(g, ['spec#3']), [])

    def test_compare(self):
        self.assertEqual(ml.compare_experiments([exp(), exp(baselineKind='B')]), 'comparable')
        self.assertEqual(ml.compare_experiments([exp(), exp()]), 'unknown')
        self.assertEqual(ml.compare_experiments([exp(), exp(baselineKind='B', goldDigest='sha256:' + 'c' * 64)]), 'unknown')
        self.assertEqual(ml.compare_experiments([exp(), exp(baselineKind='B', limits={'maxCalls': 1})]), 'unknown')

    def test_trials(self):
        r = ml.trial_distribution(['completed', 'failed'], 3)
        self.assertEqual((r['denominator'], r['not_run'], r['failed']), (3, 1, 1))
        with self.assertRaises(ValueError): ml.trial_distribution(['x'], 3)
        with self.assertRaises(ValueError): ml.trial_distribution(['completed'] * 4, 3)


if __name__ == '__main__':
    unittest.main()
