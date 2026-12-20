from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_candidate_ranking import rank, score
from rtl_candidate_search import acceptance_bundles


class RankingTest(unittest.TestCase):
    def test_acceptance_bundle_keeps_missing_roles_and_scope(self):
        refs = {
            "AC1": {"empty": dict(roles=["condition"]),
                    "rd_accept": dict(roles=["expected", "observable"]),
                    "ptr": dict(roles=["observable"])},
            "AC2": {"ptr": dict(roles=["observable"])},
        }
        def group(signal, mode, roles, ids, start):
            return dict(signal=signal, mode=mode, signalRoles=roles, acceptanceIds=ids,
                        candidates=[dict(artifact="RTL", byteStart=start, byteEnd=start+1,
                                         symbol=signal, span=dict(startLine=start))])
        groups = [
            group("empty", "control", ["condition"], ["AC1"], 1),
            group("rd_accept", "write", ["expected", "observable"], ["AC1"], 2),
            group("ptr", "read", ["observable"], ["AC1", "AC2"], 3),
        ]
        first, second = acceptance_bundles(refs, groups, ["AC1", "AC2"])
        self.assertEqual([c["symbol"] for c in first["candidates"]], ["rd_accept", "empty"])
        self.assertEqual(first["missing"], [("observable", "ptr")])
        self.assertEqual(second["candidates"], [])
        self.assertEqual(second["missing"], [("observable", "ptr")])
        limited = acceptance_bundles(refs, groups, ["AC1"], limit=1)[0]
        self.assertEqual(len(limited["candidates"]), 1)
        self.assertIn(("condition", "empty"), limited["missing"])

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
