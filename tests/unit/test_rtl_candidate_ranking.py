from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rtl_candidate_ranking import rank, score
from rtl_candidate_search import (acceptance_bundles, candidate_acceptance_page, acceptance_signal_index,
                                  RtlCandidateIndex, POSTING_BITS)


class RankingTest(unittest.TestCase):
    def test_high_cardinality_bitmap_merge_matches_keyed_reference(self):
        entries = [(f's{i}', [((j, j + 1, 'read'), dict(symbol=f'm{j % 3}.q{j}', marker=i))
                              for j in range(i % 7, 600, 7)]) for i in range(1100)]
        entries.append(('empty', []))
        items = {key: item for _, rows in entries for key, item in rows}
        keys = sorted(items)
        ordinal = {key: i for i, key in enumerate(keys)}
        expected = {symbol: {} for symbol, _ in entries}
        for symbol, rows in entries:
            for key, _ in rows:
                block, bit = divmod(ordinal[key], POSTING_BITS)
                expected[symbol][block] = expected[symbol].get(block, 0) | (1 << bit)
        ordered, postings, modules = RtlCandidateIndex._build_bitmap_keyed(entries)
        self.assertEqual((ordered, postings, modules), RtlCandidateIndex._build_bitmap_stream(entries))
        self.assertEqual(ordered, [items[key] for key in keys])
        self.assertEqual(postings, expected)
        for i, item in enumerate(ordered):
            block, bit = divmod(i, POSTING_BITS)
            self.assertTrue(modules[item['symbol'].split('.')[0]][block] & (1 << bit))

    def test_signal_index_reuses_parsed_acceptance_and_matches_scan(self):
        from spec_expression import parse_expected
        acceptance = [dict(id=f'A{i}', expected='q=1' if i % 2 else 'other=0',
                           observables=['q'] if i % 3 == 0 else []) for i in range(40)]
        model = SimpleNamespace()
        with patch('spec_expression.parse_expected', wraps=parse_expected) as parse:
            index = acceptance_signal_index(model, 'REQ', acceptance)
            self.assertIs(index, acceptance_signal_index(model, 'REQ', acceptance))
            self.assertEqual(parse.call_count, len(acceptance))
        for signal in ('q', 'other', 'missing'):
            for offset in (0, 8, 16, 40):
                self.assertEqual(index.page(signal, offset), candidate_acceptance_page(acceptance, signal, offset))

    def test_candidate_acceptance_pages_preserve_order_and_filter(self):
        acceptance = [dict(id=f"AC-{i}", condition="enable", expected="q=1" if i % 2 == 0 else "other=0",
                           observables=["q"] if i % 2 == 0 else ["other"], timing="sample[n]")
                      for i in range(35)]
        first, cursor = candidate_acceptance_page(acceptance, "q")
        self.assertEqual(([a["id"] for a in first], cursor), ([f"AC-{i}" for i in range(0, 16, 2)], 8))
        second, cursor = candidate_acceptance_page(acceptance, "q", cursor)
        self.assertEqual((len(second), cursor), (8, 16))
        last, cursor = candidate_acceptance_page(acceptance, "q", cursor)
        self.assertEqual(([a["id"] for a in last], cursor), (["AC-32", "AC-34"], None))
        self.assertEqual(candidate_acceptance_page(acceptance, "missing"), ([], None))
        with self.assertRaises(ValueError):
            candidate_acceptance_page(acceptance, "q", -1)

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
        self.assertEqual(first['structuralCoverage'], dict(complete=False, required=4, found=3, scope='identified_roles'))
        scoped = [dict(g, snapshotId='S', profileId='P') for g in groups]
        scoped[1]['snapshotId'] = 'old'
        result = acceptance_bundles(refs, scoped, ['AC1'], snapshot_id='S', profile_id='P')[0]
        self.assertIn(('expected', 'rd_accept'), result['missing'])
        self.assertEqual(result['structuralCoverage']['found'], 1)
        scoped[0]['truncated'] = True
        limited = acceptance_bundles(refs, scoped, ['AC1'], limit=1, snapshot_id='S', profile_id='P',
                                    descriptions={'AC1': ['expected_unparsed']})[0]
        self.assertIn('search_truncated', limited['limitations'])
        self.assertIn('expected_unparsed', limited['limitations'])
        self.assertIn('bundle_limit', limited['limitations'])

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
