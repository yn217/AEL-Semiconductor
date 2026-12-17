from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_candidate_ranking import rank, score


class RankingTest(unittest.TestCase):
    def test_unknown_not_renormalized(self):
        result = score({'role': dict(value=1, evidence='role review'),
                        'terms': dict(value=.5, evidence='identifier')})
        self.assertEqual((result['score'], result['knownWeight']), (32.5, 40))
        self.assertIsNone(result['featureValues']['timing']['value'])

    def test_contradictions_and_stable_order(self):
        candidates = [
            dict(canonicalKey='b'), dict(canonicalKey='a'),
            dict(canonicalKey='c', features={'role': dict(value=1, evidence='role')},
                 contradictions=['reset priority differs'])]
        self.assertEqual([c['canonicalKey'] for c in rank(candidates)], ['a', 'b', 'c'])
        self.assertEqual(rank(candidates)[-1]['contradictions'], ['reset priority differs'])

    def test_invalid_evidence_rejected(self):
        with self.assertRaises(ValueError):
            score({'role': dict(value=1)})
        with self.assertRaises(ValueError):
            score({'timing': dict(value=.9, evidence='guess')})
        with self.assertRaises(ValueError):
            rank([dict(canonicalKey='a'), dict(canonicalKey='a')])
