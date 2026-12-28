import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ai_verification_generation import GenerationRun, GenerationError, target_key, validate_candidate


def keys(n, profile='P1'):
    return [target_key(f'OB-{i}', profile, 'v1') for i in range(n)]


def cand(key, **kw):
    ob = key and __import__('json').loads(key)[0]
    c = {'preconditions': ['idle'], 'stimulus': ['push'], 'expected': [{'checkpoint': 'cp1', 'check': 'full=1'}],
         'observables': ['full'],
         'obligationRefs': [ob], 'profiles': ['P1'], 'method': 'sim', 'limitations': [],
         'sourceAnchorRefs': ['A1'], 'expectedOrigin': 'approved_spec', 'detectionRationale': 'flag stuck'}
    c.update(kw)
    return c


def run(n, **kw):
    ks = keys(n)
    return GenerationRun('S1', 'P1', iter(ks), anchors={k: {'A1'} for k in ks}, **kw), ks


def ok(r, k):
    r.independent_review(k, 'rev', 'gen', lambda c: {'sideEffect': True, 'retention': True, 'conditionInversion': True})


class Gen(unittest.TestCase):
    def test_batch_limit_five_and_lazy_enumeration(self):
        r, ks = run(120)
        b = r.next_batch()
        self.assertEqual(len(b['targets']), 5)
        self.assertFalse(r.exhausted)
        self.assertEqual(r.next_batch(budget=2)['targets'].__len__(), 2)
        self.assertTrue(r.next_batch(budget=0)['partial'])

    def test_partial_response_requeues_missing_GEN_D03(self):
        r, ks = run(5)
        b = r.next_batch()['targets']
        r.submit('S1', {k: [cand(k)] for k in b[:3]})
        self.assertEqual([r.targets[k]['state'] for k in b], ['awaiting_independent'] * 3 + ['queued'] * 2)
        self.assertEqual(r.targets[b[3]]['reason'], 'missing from model response')

    def test_empty_response_not_done(self):
        r, ks = run(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: []})
        self.assertNotEqual(r.targets[k]['state'], 'awaiting_independent')
        self.assertEqual(r.counts()['targetsProcessed'], 0)

    def test_refusal_retries_with_reason_then_fails(self):
        r, ks = run(1, max_attempts=2)
        k = ks[0]
        for expected in ('queued', 'failed'):
            r.next_batch()
            r.submit('S1', {k: {'refused': 'policy'}})
            self.assertEqual(r.targets[k]['state'], expected)
        self.assertIn('policy', r.targets[k]['reason'])
        self.assertEqual(r.next_batch()['targets'], [])

    def test_stale_snapshot_rejected_GEN_D08(self):
        r, ks = run(1)
        k = r.next_batch()['targets'][0]
        with self.assertRaises(GenerationError):
            r.submit('S0', {k: [cand(k)]})
        self.assertEqual(r.targets[k]['state'], 'in_flight')
        r.mark_stale('S2')
        self.assertEqual(r.targets[k]['state'], 'stale')
        self.assertEqual(r.snapshot, 'S1')
        self.assertEqual(r.next_batch()['targets'], [])
        resumed = GenerationRun.from_json(r.to_json())
        with self.assertRaises(GenerationError):
            resumed.submit('S1', {k: [cand(k)]})
        with self.assertRaises(GenerationError):
            resumed.submit('S2', {k: [cand(k)]})
        self.assertTrue(resumed.next_batch()['partial'])

    def test_unknown_response_key_rejected(self):
        r, ks = run(2)
        r.next_batch()
        with self.assertRaises(GenerationError):
            r.submit('S1', {'nope': []})

    def test_validation_rejects_stimulus_only_and_tbd_expected_GEN_D04_D05(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, expected=[]), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, expectedOrigin='TBD'), k, {'A1'}))
        self.assertEqual(validate_candidate(cand(k, expectedOrigin='TBD', expected=[]), k, {'A1'}), [])

    def test_validation_evidence_and_refs(self):
        k = keys(1)[0]
        self.assertTrue(validate_candidate(cand(k, sourceAnchorRefs=['ZZ']), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, obligationRefs=['OB-9']), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, profiles=['P2']), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, observables=[]), k, {'A1'}))
        self.assertTrue(validate_candidate(cand(k, detectionRationale=''), k, {'A1'}))

    def test_invalid_candidates_leave_target_blocked_after_attempts(self):
        r, ks = run(1, max_attempts=1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: [cand(k, expected=[])]})
        self.assertEqual(r.targets[k]['state'], 'blocked')

    def test_profile_mismatch_rejected(self):
        r = GenerationRun('S1', 'P1', [target_key('OB', 'P2', 'v1')])
        with self.assertRaises(GenerationError):
            r.enumerate_targets()

    def test_independent_review_and_unknown(self):
        r, ks = run(2)
        a, b = r.next_batch()['targets']
        r.submit('S1', {a: [cand(a)], b: [cand(b)]})
        with self.assertRaises(GenerationError):
            r.independent_review(a, 'gen', 'gen', lambda c: {})
        ok(r, a)
        self.assertEqual(r.targets[a]['state'], 'needs_review')
        r.independent_review(b, 'rev', 'gen', lambda c: {'sideEffect': True, 'retention': None})
        self.assertEqual(r.targets[b]['state'], 'awaiting_independent')
        self.assertEqual(r.targets[b]['reason'], 'independent check unknown')
        with self.assertRaises(GenerationError):
            ok(r, a)

    def test_tbd_and_mixed_independent_results_do_not_complete_invalid_candidates(self):
        r, ks = run(2, max_attempts=1)
        a, b = r.next_batch()['targets']
        r.submit('S1', {a: [cand(a, expectedOrigin='TBD', expected=[])],
                        b: [cand(b), cand(b)]})
        self.assertEqual(r.targets[a]['state'], 'blocked')
        checks = iter([{'sideEffect': True, 'retention': True, 'conditionInversion': True},
                       {'sideEffect': 1, 'retention': True, 'conditionInversion': True}])
        r.independent_review(b, 'rev', 'gen', lambda c: next(checks))
        self.assertEqual(r.targets[b]['state'], 'needs_review')
        self.assertEqual(r.counts()['candidatesValid'], 1)
        self.assertIsNone(r.candidates[b][1]['independent']['sideEffect'])

    def test_target_key_rejects_unbound_expectation(self):
        with self.assertRaises(GenerationError):
            target_key('OB', 'P1', 'v1', expectationId='E1')
        with self.assertRaises(GenerationError):
            target_key('OB', 'P1', 'v1', caseId='')

    def test_duplicates_flagged_obligation_kept_GEN_D07(self):
        r, ks = run(1)
        k = r.next_batch()['targets'][0]
        r.submit('S1', {k: [cand(k)]})
        r.check_duplicates(k, lambda c: ['PAT-9'])
        self.assertEqual(r.candidates[k][0]['duplicates'], ['PAT-9'])
        self.assertIn(k, r.targets)

    def test_counts_separate_GEN_D01_D02(self):
        r2, _ = run(120)
        r2.enumerate_targets()
        for _ in range(8):
            b = r2.next_batch()['targets']
            r2.submit('S1', {k: [cand(k), cand(k, observables=[])] for k in b})
            for k in b:
                ok(r2, k)
        c = r2.counts()
        self.assertEqual((c['targetsProcessed'], c['unprocessed'], c['candidatesGenerated'], c['candidatesValid']),
                         (40, 80, 80, 40))
        self.assertEqual((c['humanApproved'], c['obligationsSatisfied']), (0, None))

    def test_serializable(self):
        r, ks = run(1)
        r.next_batch()
        self.assertIn('"snapshot": "S1"', r.to_json())

    def test_attempt_provenance_is_recorded_and_survives_resume(self):
        r, ks = run(1)
        r.next_batch()
        prov = {ks[0]: dict(modelVersion='m-1', promptVersion='p-1', inputDigest='d' * 64, outputRef='out/1')}
        r.submit('S1', {ks[0]: [cand(ks[0])]}, provenance=prov)
        restored = GenerationRun.from_json(r.to_json(), keys=[])
        rec = restored.targets[ks[0]]['attemptRecords']
        self.assertEqual(rec, [dict(modelVersion='m-1', promptVersion='p-1', inputDigest='d' * 64,
                                    outputRef='out/1', diagnostics=None, attempt=1)])

    def test_attempt_without_provenance_records_nulls_not_omitted(self):
        r, ks = run(1)
        r.next_batch()
        r.submit('S1', {ks[0]: {'refused': 'policy'}})
        rec = r.targets[ks[0]]['attemptRecords'][0]
        self.assertEqual({f: rec[f] for f in ('modelVersion', 'promptVersion', 'inputDigest', 'outputRef')},
                         dict(modelVersion=None, promptVersion=None, inputDigest=None, outputRef=None))

    def test_stop_at_50_then_resume_keeps_70_AI_81_01_02(self):
        import os, tempfile
        r, ks = run(120)
        r.enumerate_targets()
        for _ in range(10):
            b = r.next_batch()['targets']
            r.submit('S1', {k: [cand(k)] for k in b})
            for k in b:
                ok(r, k)
        lost = r.next_batch()['targets']
        self.assertEqual(r.counts()['targetsProcessed'], 50)
        self.assertEqual(r.counts()['unprocessed'], 70)
        path = os.path.join(tempfile.mkdtemp(), 'queue.json')
        r.save(path)
        self.assertEqual([f for f in os.listdir(os.path.dirname(path)) if f.endswith('.tmp')], [])
        r2 = GenerationRun.load(path, iter(ks))
        self.assertEqual(len(r2.targets), 120)
        self.assertEqual(r2.counts()['unprocessed'], 70)
        self.assertTrue(all(r2.targets[k]['state'] == 'queued' for k in lost))
        self.assertEqual(r2.targets[lost[0]]['attempts'], 0)
        while True:
            b = r2.next_batch()['targets']
            if not b:
                break
            r2.submit('S1', {k: [cand(k)] for k in b})
            for k in b:
                ok(r2, k)
        c = r2.counts()
        self.assertEqual((c['targetsRegistered'], c['targetsProcessed'], c['unprocessed']), (120, 120, 0))

    def test_resume_keeps_lazy_cursor_without_duplicates(self):
        r, ks = run(20)
        r.next_batch()
        r2 = GenerationRun.from_json(r.to_json(), iter(ks))
        r2.enumerate_targets()
        self.assertEqual(len(r2.targets), 20)
        self.assertTrue(r2.exhausted)


if __name__ == '__main__':
    unittest.main()
