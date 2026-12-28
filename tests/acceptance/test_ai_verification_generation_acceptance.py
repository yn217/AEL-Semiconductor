"""docs/81 §5 / §7.5 acceptance (AI-81-01..04, GEN-D01..D08). Expected values come from the spec, not from output."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ai_verification_generation import GenerationRun, GenerationError, target_key, validate_candidate

CASES = {c['id']: c for c in json.loads((ROOT / 'tests/contracts/ai-harness-cases.json').read_text(encoding='utf8'))['cases']}
GOOD_REVIEW = lambda c: {'sideEffect': True, 'retention': True, 'conditionInversion': True}


def keys(n):
    return [target_key(f'OB-{i}', 'P1', 'v1') for i in range(n)]


def cand(key, **kw):
    c = {'preconditions': ['reset done'], 'stimulus': ['write while full'],
         'expected': [{'checkpoint': 'cp1', 'check': 'wr_ptr unchanged'}],
         'observables': ['wr_ptr'], 'obligationRefs': [json.loads(key)[0]], 'profiles': ['P1'], 'method': 'sim',
         'limitations': [], 'sourceAnchorRefs': ['A1'], 'expectedOrigin': 'approved_spec',
         'detectionRationale': 'pointer advanced on rejected write'}
    c.update(kw)
    return c


def make(n, **kw):
    ks = keys(n)
    return GenerationRun('S1', 'P1', iter(ks), anchors={k: {'A1'} for k in ks}, **kw), ks


def process(r, targets, **kw):
    r.submit('S1', {k: [cand(k, **kw)] for k in targets})
    for k in targets:
        r.independent_review(k, 'rev', 'gen', GOOD_REVIEW)


def drive(r, n_targets):
    done = 0
    while done < n_targets:
        b = r.next_batch(budget=min(5, n_targets - done))['targets']
        process(r, b)
        done += len(b)


class AI8101(unittest.TestCase):
    def test_50_of_120_then_stop_keeps_70(self):
        exp = CASES['GEN-D01']['expected']['remaining']
        r, _ = make(120)
        r.enumerate_targets()
        drive(r, CASES['GEN-D01']['input']['returnedUniqueTargets'])
        c = r.counts()
        self.assertEqual((c['targetsRegistered'], c['targetsProcessed'], c['unprocessed']), (120, 50, exp))
        self.assertTrue(c['partial'])
        self.assertEqual(c['byState']['queued'], 70)

    def test_fault_40_targets_done_does_not_give_70(self):
        r, _ = make(120)
        r.enumerate_targets()
        drive(r, 40)
        self.assertNotEqual(r.counts()['unprocessed'], 70)

    def test_tbd_kept_as_tbd_and_stimulus_only_incomplete(self):
        k = keys(1)[0]
        self.assertEqual(validate_candidate(cand(k, expectedOrigin='TBD', expected=[]), k, {'A1'}), [])
        self.assertTrue(validate_candidate(cand(k, expected=[]), k, {'A1'}))
        r, _ = make(1, max_attempts=1)
        kk = r.next_batch()['targets'][0]
        r.submit('S1', {kk: [cand(kk, expected=[])]})
        self.assertNotEqual(r.targets[kk]['state'], 'needs_review')
        self.assertEqual(r.counts()['targetsProcessed'], 0)


class AI8102(unittest.TestCase):
    def test_serialized_state_keeps_every_target(self):
        r, ks = make(120)
        r.enumerate_targets()
        drive(r, 10)
        saved = json.loads(r.to_json())
        self.assertEqual(set(saved['targets']), set(ks))

    def test_resume_from_saved_state_loses_nothing(self):
        r, ks = make(20)
        r.enumerate_targets()
        drive(r, 5)
        before = r.counts()
        r2 = GenerationRun.from_json(r.to_json())
        self.assertEqual(r2.counts(), before)
        self.assertEqual(set(r2.targets), set(ks))

    def test_fault_missing_response_does_not_drop_targets(self):
        r, _ = make(3)
        b = r.next_batch()['targets']
        r.submit('S1', {})
        self.assertEqual(set(r.targets), set(b))
        self.assertTrue(all(r.targets[k]['state'] in ('queued', 'needs_input') for k in b))


class AI8103(unittest.TestCase):
    def test_anchor_present_accepted(self):
        k = keys(1)[0]
        self.assertEqual(validate_candidate(cand(k), k, {'A1'}), [])

    def test_missing_anchor_rejected(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, sourceAnchorRefs=['NOPE']), k, {'A1'}))

    def test_anchor_of_other_version_rejected(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, sourceAnchorRefs=['A1@old']), k, {'A1@new'}))

    def test_approved_spec_without_anchor_rejected(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, sourceAnchorRefs=[]), k, {'A1'}))


class AI8104(unittest.TestCase):
    def test_valid_candidate_ends_in_needs_review_not_approved(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        process(r, [k])
        self.assertEqual(r.targets[k]['state'], 'needs_review')
        c = r.counts()
        self.assertEqual((c['humanApproved'], c['obligationsSatisfied']), (0, None))

    def test_fault_no_independent_review_means_not_review_ready(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: [cand(k)]})
        self.assertEqual(r.targets[k]['state'], 'awaiting_independent')
        self.assertEqual(r.counts()['humanApproved'], 0)

    def test_self_review_rejected(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: [cand(k)]})
        with self.assertRaises(GenerationError):
            r.independent_review(k, 'gen', 'gen', GOOD_REVIEW)


class GenD(unittest.TestCase):
    def test_d02_50_candidates_40_targets_leaves_80(self):
        inp, exp = CASES['GEN-D02']['input'], CASES['GEN-D02']['expected']['remaining']
        r, _ = make(inp['targets'])
        r.enumerate_targets()
        done = 0
        while done < inp['returnedUniqueTargets']:
            b = r.next_batch(budget=min(5, inp['returnedUniqueTargets'] - done))['targets']
            r.submit('S1', {k: [cand(k)] + ([cand(k)] if done + i < 10 else []) for i, k in enumerate(b)})
            for k in b:
                r.independent_review(k, 'rev', 'gen', GOOD_REVIEW)
            done += len(b)
        c = r.counts()
        self.assertEqual(c['candidatesGenerated'], inp['candidates'])
        self.assertEqual(c['unprocessed'], exp)

    def test_d02_fault_candidate_count_is_not_target_count(self):
        r, _ = make(120)
        r.enumerate_targets()
        drive(r, 40)
        self.assertNotEqual(r.counts()['unprocessed'], 120 - 50)

    def test_d03_three_of_five_requeues_two(self):
        inp, exp = CASES['GEN-D03']['input'], CASES['GEN-D03']['expected']['requeue']
        r, _ = make(5)
        b = r.next_batch()['targets']
        r.submit('S1', {k: [cand(k)] for k in b[:3]})
        requeued = [k for k in b if r.targets[k]['state'] == 'queued']
        self.assertEqual(requeued, b[3:])
        self.assertEqual(len(requeued), len(exp))
        self.assertEqual(len(inp['requested']) - len(inp['returned']), len(exp))

    def test_d03_fault_empty_not_completion(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: []})
        self.assertNotEqual(r.targets[k]['state'], 'awaiting_independent')

    def test_d04_stimulus_only_rejected_and_complete_accepted(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, expected=[]), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, expected=None), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k), k, {'A1'}), [])

    def test_d05_tbd_not_fabricated(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, expectedOrigin='TBD', expected=['full=1']), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k, expectedOrigin='TBD', expected=[]), k, {'A1'}), [])

    def test_d06_checkpoint_missing_or_empty_rejected(self):
        k = keys(1)[0]
        for item in ({'check': 'wr_ptr unchanged'}, {'checkpoint': '', 'check': 'x'}, {'checkpoint': 3, 'check': 'x'}):
            self.assertTrue(validate_candidate(cand(k, expected=[item]), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k, expected=[{'checkpoint': 'cp1', 'check': 'x'}]), k, {'A1'}), [])

    def test_d06_expected_item_must_be_object_with_checkpoint(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, expected=['no checkpoint']), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, expected=[{'checkpoint': 'cp1', 'check': 'x'}, 'no checkpoint']), k, {'A1'}))

    def test_stimulus_and_preconditions_items_must_be_text(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, stimulus=[123]), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, preconditions=[None]), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k, stimulus=['write while full']), k, {'A1'}), [])

    def test_expected_item_without_check_is_rejected(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, expected=[{'checkpoint': 'cp1'}]), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k, expected=[{'checkpoint': 'cp1', 'check': 'x'}]), k, {'A1'}), [])

    def test_observables_must_be_non_empty_text(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, observables=[None]), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k, observables=['wr_ptr']), k, {'A1'}), [])

    def test_d06_pointer_hold_and_occupancy_in_separate_checkpoints(self):
        k = keys(1)[0]
        sep = [{'checkpoint': 'cp1', 'check': 'wr_ptr unchanged'},
               {'checkpoint': 'cp2', 'check': 'occupancy updated by read'}]
        mixed = [{'checkpoint': 'cp1', 'check': 'wr_ptr unchanged'},
                 {'checkpoint': 'cp1', 'check': 'occupancy updated by read'}]
        self.assertEqual(validate_candidate(cand(k, expected=sep), k, {'A1'}), [])
        self.assertTrue(validate_candidate(cand(k, expected=mixed), k, {'A1'}))

    def test_d07_duplicate_keeps_original_obligation(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: [cand(k)]})
        r.check_duplicates(k, lambda c: ['PAT-9'])
        self.assertEqual(r.candidates[k][0]['duplicates'], ['PAT-9'])
        self.assertIn(k, r.targets)
        self.assertEqual(r.counts()['targetsRegistered'], 1)
        self.assertEqual(r.counts()['unprocessed'], 1)

    def test_d07_fault_no_duplicate_detected_records_nothing(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: [cand(k)]})
        r.check_duplicates(k, lambda c: [])
        self.assertEqual(r.candidates[k][0]['duplicates'], [])
        r.check_duplicates(k, lambda c: ['PAT-9'])
        self.assertNotEqual(r.candidates[k][0]['duplicates'], [])

    def test_d07_fault_duplicate_flag_does_not_remove_or_complete_obligation(self):
        r, _ = make(2)
        r.enumerate_targets()
        ks = r.next_batch()['targets']
        r.submit('S1', {k: [cand(k)] for k in ks})
        before = r.counts()
        for k in ks:
            r.check_duplicates(k, lambda c: ['PAT-9'])
        after = r.counts()
        self.assertEqual(set(r.targets), set(ks))
        self.assertEqual(after['targetsRegistered'], before['targetsRegistered'])
        self.assertEqual(after['unprocessed'], before['unprocessed'])
        self.assertEqual(after['humanApproved'], 0)

    def test_d08_stale_response_rejected_current_accepted(self):
        r, _ = make(1)
        k = r.next_batch()['targets'][0]
        with self.assertRaises(GenerationError):
            r.submit('S0', {k: [cand(k)]})
        self.assertEqual(r.targets[k]['state'], 'in_flight')
        self.assertFalse(r.candidates)
        r.submit('S1', {k: [cand(k)]})
        self.assertEqual(r.targets[k]['state'], 'awaiting_independent')


if __name__ == '__main__':
    unittest.main()
