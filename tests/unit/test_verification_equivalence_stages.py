import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from verification_equivalence import (build_hash_index, find_candidates, confirm_candidate, classify,
                                      classify_pair, signature_hash)

CHK = dict(id='c1', observationRef='full', time='t1', expected='1')


def sig(i, **kw):
    d = dict(id=i, profileId='p', scopeRef='s', preconditionRefs=['A'], stimulusSequence=['push', 'pop'],
             temporalRelations=[['push', 'before', 'pop']], resourceRelations=[], expectedChecks=[CHK],
             obligationRefs=['O1'], semanticVersion='1')
    d.update(kw)
    return d


def by_id(result):
    return {c['rightId']: c for c in result['candidates']}


class StageTests(unittest.TestCase):
    def test_hash_index_finds_exact_among_many(self):
        pool = [sig('A'), sig('B', stimulusSequence=['pop']), sig('C', expectedChecks=[dict(CHK, id='z')])]
        index = build_hash_index(pool)
        self.assertEqual(index[signature_hash(sig('T'))], ['A', 'C'])
        r = by_id(find_candidates(sig('T'), pool))
        self.assertEqual((r['A']['classification'], r['A']['stage']), ('exact', 'hash'))
        self.assertEqual(r['C']['classification'], 'exact')
        self.assertEqual(r['B']['classification'], 'distinct')

    def test_self_excluded_and_invalid_pool_entry_skipped(self):
        bad = dict(id='BAD', profileId='p')
        res = find_candidates(sig('T'), [sig('T'), bad])
        self.assertNotIn('T', by_id(res))
        self.assertNotIn('BAD', build_hash_index([bad]).get('x', []))
        self.assertEqual(build_hash_index([bad]), {})

    def test_filter_by_profile_scope_observation_time(self):
        pool = [sig('P', profileId='q'), sig('S', scopeRef='t'),
                sig('O', expectedChecks=[dict(CHK, observationRef='empty')]),
                sig('M', expectedChecks=[dict(CHK, time='t2')])]
        res = find_candidates(sig('T'), pool)
        self.assertEqual(res['candidates'], [])
        reasons = {e['id']: e['reason'] for e in res['excluded']}
        self.assertEqual(reasons, {'P': 'profile differs', 'S': 'scope differs',
                                   'O': 'no shared observation point', 'M': 'no shared time'})

    def test_filter_disabled_and_missing_info_not_excluded(self):
        o = sig('O', expectedChecks=[dict(CHK, observationRef='empty')])
        self.assertEqual(len(find_candidates(sig('T'), [o], observation_refs=False)['candidates']), 1)
        nameless = sig('N', expectedChecks=[dict(id='c9', expected='1')])
        self.assertEqual(len(find_candidates(sig('T'), [nameless])['candidates']), 1)

    def test_condition_difference_uses_solver_results_per_candidate(self):
        wide = sig('W', preconditionRefs=['A', 'B'])
        sr = {'W': dict(leftInRight={'taskId': 'x', 'status': 'unsat', 'assumptionStatus': 'consistent',
                                    'snapshotId': 's1', 'profileId': 'p'},
                        rightInLeft={'taskId': 'y', 'status': 'sat', 'assumptionStatus': 'consistent',
                                    'snapshotId': 's1', 'profileId': 'p'})}
        r = by_id(find_candidates(sig('T'), [wide], sr, snapshot_id='s1'))['W']
        self.assertEqual(r['classification'], 'left_included')
        self.assertEqual(r['direction'], 'left_in_right')
        self.assertEqual(by_id(find_candidates(sig('T'), [wide]))['W']['classification'], 'unknown')

    def test_no_solver_means_no_syntactic_inclusion(self):
        wide = sig('W', preconditionRefs=['A', 'B'])
        for r in (classify(sig('T'), wide), classify_pair(sig('T'), wide), classify_pair(wide, sig('T'))):
            self.assertEqual(r['classification'], 'unknown')
            self.assertNotIn(r['classification'], ('left_included', 'right_included'))


class ReviewGateTests(unittest.TestCase):
    def candidates(self):
        pool = [sig('A'), sig('B', stimulusSequence=['pop']), sig('U', profileId='q')]
        return by_id(find_candidates(sig('T', profileId='p'), pool))

    def test_reviewable_starts_pending_others_not_applicable(self):
        r = self.candidates()
        self.assertEqual(r['A']['review']['state'], 'pending_review')
        self.assertEqual(r['B']['review']['state'], 'not_applicable')

    def test_confirm_requires_independent_human(self):
        a = self.candidates()['A']
        ok = confirm_candidate(a, dict(kind='human', id='rev'), author_id='auth')
        self.assertEqual(ok['review'], dict(state='confirmed', reviewer='rev'))
        self.assertEqual(a['review']['state'], 'pending_review')
        for reviewer, author in ((dict(kind='ai', id='bot'), 'auth'), (dict(kind='human', id='auth'), 'auth'),
                                 (None, None), (dict(kind='human'), None)):
            with self.assertRaises(ValueError):
                confirm_candidate(a, reviewer, author_id=author)

    def test_unreviewable_classes_cannot_be_confirmed(self):
        r = self.candidates()['B']
        with self.assertRaises(ValueError):
            confirm_candidate(r, dict(kind='human', id='rev'))
        unknown = classify(sig('T'), sig('W', preconditionRefs=['A', 'B']))
        with self.assertRaises(ValueError):
            confirm_candidate(unknown, dict(kind='human', id='rev'))


if __name__ == '__main__':
    unittest.main()
