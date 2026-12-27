from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from types import SimpleNamespace
from coherency_exploration import MODIFIERS, OPERATIONS, explore, is_current
from interaction_cases import register_coherency_candidates
from coverage_report import map_coherency_candidates

BASE = dict(profile='P1', snapshot='S1', operations=list(OPERATIONS))


def find(result, ops, relation, modifier):
    return next(i for i in result['items'] if i['ops'] == ops and i['relation'] == relation and i['modifier'] == modifier)


class ExplorationTests(unittest.TestCase):
    def test_enumerates_all_axes(self):
        result = explore(BASE)
        self.assertEqual(result['summary']['total'], 15 * 2 * len(MODIFIERS))
        self.assertEqual({i['modifier'] for i in result['items']}, set(MODIFIERS))
        self.assertEqual(result['summary']['unexplored'], result['summary']['total'])
        self.assertFalse(result['summary']['complete'])
        self.assertEqual(len({i['id'] for i in result['items']}), result['summary']['total'])

    def test_different_line_is_not_same_line_conflict(self):  # COH-D05
        result = explore(BASE)
        self.assertFalse(find(result, ['write', 'write'], 'different_line', 'conflicting_owner')['sameLineConflict'])
        self.assertTrue(find(result, ['write', 'write'], 'same_line', 'conflicting_owner')['sameLineConflict'])

    def test_unsourced_expectation_stays_unknown(self):
        result = explore(dict(BASE, expectations=[dict(match=dict(ops=['evict', 'snoop']), outcome='x')]))
        item = find(result, ['evict', 'snoop'], 'same_line', 'dirty')
        self.assertEqual(item['expected'], 'unknown')
        self.assertEqual(len(result['rejectedRules']), 1)

    def test_sourced_expectation_and_conflict(self):
        good = dict(match=dict(ops=['evict', 'snoop'], relation='same_line'), outcome='A', anchors=['a1'])
        result = explore(dict(BASE, expectations=[good]))
        self.assertEqual(find(result, ['evict', 'snoop'], 'same_line', 'clean')['expected'], 'A')
        self.assertEqual(find(result, ['evict', 'snoop'], 'different_line', 'clean')['expected'], 'unknown')
        other = dict(good, outcome='B')
        result = explore(dict(BASE, expectations=[good, other]))
        item = find(result, ['evict', 'snoop'], 'same_line', 'clean')
        self.assertEqual(item['expected'], 'unknown')
        self.assertTrue(item['expectationConflict'])

    def test_out_of_scope_needs_reason_and_anchor(self):
        bad = dict(match=dict(modifier='agent_reset'))
        result = explore(dict(BASE, exclusions=[bad]))
        self.assertEqual(result['summary']['outOfScope'], 0)
        self.assertEqual(len(result['rejectedRules']), 1)
        good = dict(match=dict(modifier='agent_reset'), reason='no reset in this profile', anchors=['s7'])
        result = explore(dict(BASE, exclusions=[good]))
        item = find(result, ['read', 'read'], 'same_line', 'agent_reset')
        self.assertEqual(item['status'], 'out_of_scope')
        self.assertEqual(item['sourceAnchorRefs'], ['s7'])
        self.assertEqual(find(result, ['read', 'read'], 'same_line', 'dirty')['status'], 'unexplored')
        self.assertEqual(result['summary']['outOfScope'], 15 * 2)

    def test_obligation_mapping_and_unmapped(self):
        result = explore(dict(BASE, obligations=[dict(id='OBL-1', match=dict(modifier='barrier'))]))
        self.assertEqual(find(result, ['read', 'write'], 'same_line', 'barrier')['obligationRefs'], ['OBL-1'])
        item = find(result, ['read', 'write'], 'same_line', 'dirty')
        self.assertEqual(item['obligationRefs'], [])
        self.assertFalse(item['obligationMapped'])
        self.assertEqual(result['summary']['unmappedToObligation'], 15 * 2 * 5)

    def test_profile_and_snapshot_change_identity_and_currency(self):
        a, b = explore(BASE), explore(dict(BASE, profile='P2'))
        self.assertNotEqual(a['items'][0]['id'], b['items'][0]['id'])
        self.assertTrue(is_current(a, 'P1', 'S1'))
        self.assertFalse(is_current(a, 'P1', 'S2'))
        self.assertEqual(explore(dict(BASE, snapshot='S2'))['items'][0]['id'], a['items'][0]['id'])

    def test_subset_of_operations(self):
        self.assertEqual(explore(dict(BASE, operations=['read']))['summary']['total'], 2 * len(MODIFIERS))

    def test_invalid_input(self):
        for bad in (None, dict(BASE, profile=''), dict(BASE, snapshot=None), dict(BASE, operations=[]),
                    dict(BASE, operations=['read', 'read']), dict(BASE, operations=['fence']),
                    dict(BASE, obligations=[dict(match=dict(modifier='dirty'))]),
                    dict(BASE, exclusions=[dict(match=dict(modifier='nope'))]),
                    dict(BASE, expectations=[dict(match={})]),
                    dict(BASE, expectations=[dict(match=dict(color='x'))])):
            with self.assertRaises(ValueError):
                explore(bad)


class RegistrationTests(unittest.TestCase):
    def model(self, *ids):
        return SimpleNamespace(profile='P1', by_kind={'VerificationObligation': [dict(id=i, profileId='P1') for i in ids]})

    def explored(self):
        return explore(dict(BASE,
                            obligations=[dict(id='OB1', match=dict(modifier='barrier')),
                                         dict(id='OBX', match=dict(modifier='dirty'))],
                            exclusions=[dict(match=dict(modifier='agent_reset'), reason='none', anchors=['s7'])]))

    def test_registration_and_09_mapping(self):
        r = self.explored()
        reg = register_coherency_candidates(r, 'P1', 'S1')
        self.assertEqual(reg['rejected'], [])
        self.assertEqual(len(reg['registered']), r['summary']['total'])
        states = {c['id']: c for c in reg['registered']}
        barrier = states[find(r, ['read', 'write'], 'same_line', 'barrier')['id']]
        self.assertEqual(barrier['explorationState'], 'unexplored')
        self.assertEqual(barrier['obligationRefs'], ['OB1'])
        self.assertEqual(barrier['unknownChannels'], ['expected'])
        reset = states[find(r, ['read', 'write'], 'same_line', 'agent_reset')['id']]
        self.assertEqual(reset['explorationState'], 'out_of_scope')
        self.assertEqual(reset['reason'], 'none')
        self.assertTrue(all(c['reviewState'] == 'candidate' for c in states.values()))
        self.assertFalse(reg['behaviorVerified'])
        res = map_coherency_candidates(self.model('OB1', 'OB9'), reg['registered'])
        self.assertIn(barrier['id'], res['mapped'])
        self.assertEqual(res['mapped'][barrier['id']], ['OB1'])
        self.assertIn(reset['id'], res['outOfScope'])
        self.assertNotIn(reset['id'], res['unmapped'])
        dirty = find(r, ['read', 'write'], 'same_line', 'dirty')['id']
        self.assertEqual(res['danglingRefs'][dirty], ['OBX'])
        self.assertIn(dirty, res['unmapped'])
        self.assertEqual(res['obligationsWithoutCandidate'], ['OB9'])

    def test_profile_and_snapshot_differences_are_rejected(self):
        r = self.explored()
        self.assertEqual(register_coherency_candidates(r, 'P2')['rejected'][0]['reason'], 'profile_mismatch')
        bad = register_coherency_candidates(r, 'P1', 'S2')
        self.assertEqual(bad['rejected'][0]['reason'], 'snapshot_mismatch')
        self.assertEqual(bad['registered'], [])

    def test_duplicate_ids_are_rejected(self):
        r = self.explored()
        r['items'].append(dict(r['items'][0]))
        with self.assertRaises(ValueError):
            register_coherency_candidates(r, 'P1')


class CandidateAndEvidenceTests(unittest.TestCase):
    CANDIDATE = dict(profileId='P1', snapshotId='S1', operations=[dict(kind='write'), dict(kind='snoop')])

    def test_candidate_feeds_exploration(self):
        from coherency_exploration import model_from_candidate
        result = explore(model_from_candidate(self.CANDIDATE))
        self.assertEqual(result['summary']['total'], 3 * 2 * len(MODIFIERS))
        self.assertEqual((result['profile'], result['snapshot']), ('P1', 'S1'))

    def test_unknown_candidate_operation_rejected(self):
        from coherency_exploration import model_from_candidate
        bad = dict(self.CANDIDATE, operations=[dict(kind='fence')])
        with self.assertRaises(ValueError):
            explore(model_from_candidate(bad))

    def test_applicability_reachability_and_evidence_are_separate(self):
        excl = dict(match=dict(modifier='agent_reset'), reason='reset is out of scope', anchors=['SPEC-1'])
        result = explore(dict(BASE, exclusions=[excl]))
        excluded = find(result, ['read', 'read'], 'same_line', 'agent_reset')
        open_item = find(result, ['read', 'read'], 'same_line', 'dirty')
        self.assertEqual((excluded['applicability'], open_item['applicability']), ('not_applicable', 'unknown'))
        self.assertEqual({i['reachability'] for i in result['items']}, {'unknown'})
        self.assertEqual(open_item['evidence'], 'none')
        self.assertEqual(result['summary']['reachabilityUnknown'], result['summary']['total'])

    def test_evidence_current_then_stale_after_snapshot_change(self):
        cid = find(explore(BASE), ['read', 'read'], 'same_line', 'dirty')['id']
        ev = [dict(combinationId=cid, profile='P1', snapshot='S1', result='pass')]
        current = explore(dict(BASE, evidence=ev))
        self.assertEqual(find(current, ['read', 'read'], 'same_line', 'dirty')['evidence'], 'current')
        self.assertEqual(find(current, ['read', 'read'], 'same_line', 'dirty')['evidenceResults'], ['pass'])
        changed = explore(dict(BASE, snapshot='S2', evidence=ev))
        item = find(changed, ['read', 'read'], 'same_line', 'dirty')
        self.assertEqual((item['evidence'], item['evidenceResults']), ('stale', []))
        self.assertEqual(changed['summary']['evidenceStale'], 1)

    def test_malformed_evidence_rejected(self):
        for entry in (dict(combinationId='COH-X', profile='P1', snapshot='S1'),
                      dict(combinationId='COH-X', profile='P1', snapshot='S1', result='maybe')):
            with self.subTest(entry=entry):
                result = explore(dict(BASE, evidence=[entry]))
                self.assertEqual([r['kind'] for r in result['rejectedRules']], ['evidence'])


if __name__ == '__main__':
    unittest.main()
