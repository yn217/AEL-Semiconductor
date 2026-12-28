"""docs/81 AI-81 and GEN-D acceptance on the durable, canonical generation path.

The expected counts and outcomes below follow the specification independently of
the queue's reported counts. The FIFO examples are synthetic specification data.
"""
import json
import tempfile
import unittest
from pathlib import Path

import exploration_queue as queue
from ai_generation_queue import counts, process_reviewed_batch, start_run
from ai_verification_generation import target_key, validate_structured_candidate


def pattern(obligation):
    return {
        'title': 'Full FIFO rejects write', 'kind': 'VerificationPattern',
        'requirements': ['REQ-FULL'], 'viewpoints': ['BND'], 'profiles': ['P1'],
        'method': 'simulation', 'preconditions': [{'id': 'PRE', 'text': 'FIFO full'}],
        'stimulus': [{'id': 'WRITE', 'event': 'rising edge', 'repeat': 1, 'action': 'assert write'}],
        'expected': [{'id': 'PTR', 'stimulusRef': 'WRITE', 'timing': 'next edge',
                      'expected': 'write pointer unchanged', 'observables': ['write pointer'],
                      'obligationRefs': [obligation]}],
        'observables': ['write pointer'], 'obligationRefs': [obligation], 'limitations': [],
        'sourceAnchorRefs': ['SPEC-V1'], 'expectedOrigin': 'approved_spec',
        'detectionRationale': 'Detect an illegal write at full',
    }


def timestamp(second):
    return '2026-01-01T00:00:%02dZ' % second


class DurableGenerationAcceptance(unittest.TestCase):
    def setup_run(self, count):
        conn = queue.open_queue()
        self.addCleanup(conn.close)
        keys = [target_key('OB-%d' % n, 'P1', 'v1') for n in range(count)]
        run = dict(runId='G', projectId='P', snapshotId='S1', profileId='P1',
                   planId='PLAN', planRevision=1, inputDigest='digest-v1')
        start_run(conn, run, keys, timestamp(0))
        return conn, keys

    def batch(self, conn, keys, token, response, **overrides):
        options = dict(snapshot_id='S1', profile_id='P1', input_digest='digest-v1',
                       generator_id='generator', reviewer_id='reviewer',
                       find_duplicates=lambda candidate: [],
                       review=lambda candidate: dict(sideEffect=True, retention=True, conditionInversion=True),
                       clock=lambda: timestamp(2))
        options.update(overrides)
        return process_reviewed_batch(conn, 'G', token, timestamp(1), timestamp(30), response,
                                      {key: {'SPEC-V1'} for key in keys}, **options)

    @staticmethod
    def candidates(keys):
        return {key: [pattern(json.loads(key)[0])] for key in keys}

    def test_ai8101_d01_stop_after_fifty_keeps_seventy(self):
        conn, keys = self.setup_run(120)
        for n in range(10):
            self.batch(conn, keys, 'batch-%d' % n, self.candidates)
        result = counts(conn, 'G')
        self.assertEqual((result['targetsRegistered'], result['targetsProcessed'], result['unprocessed']),
                         (120, 50, 70))
        self.assertEqual(result['byState'], {'needs_review': 50, 'queued': 70})
        self.assertEqual((result['humanApproved'], result['obligationsSatisfied']), (0, None))
        self.assertTrue(result['partial'])

    def test_d02_fifty_candidates_do_not_count_as_fifty_targets(self):
        conn, keys = self.setup_run(120)
        for n in range(8):
            def respond(batch):
                return {key: [pattern(json.loads(key)[0])] * (2 if int(json.loads(key)[0][3:]) < 10 else 1)
                        for key in batch}
            self.batch(conn, keys, 'batch-%d' % n, respond)
        result = counts(conn, 'G')
        self.assertEqual((result['generatedCandidates'], result['targetsProcessed'], result['unprocessed']),
                         (50, 40, 80))

    def test_ai8102_d03_partial_response_requeues_and_resumes(self):
        conn, keys = self.setup_run(5)
        self.batch(conn, keys, 'partial', lambda batch: self.candidates(batch[:3]))
        self.assertEqual(counts(conn, 'G')['byState'], {'needs_review': 3, 'queued': 2})
        self.assertEqual(self.batch(conn, keys, 'resume', self.candidates), keys[3:])
        self.assertEqual(counts(conn, 'G')['byState'], {'needs_review': 5})
        self.assertEqual({row[0] for row in conn.execute('SELECT target_key FROM exploration_item')}, set(keys))

    def test_ai8102_disk_restart_recovers_expired_lease_and_rejects_late_write(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'generation.sqlite')
            keys = [target_key('OB-%d' % n, 'P1', 'v1') for n in range(2)]
            conn = queue.open_queue(path)
            run = dict(runId='G', projectId='P', snapshotId='S1', profileId='P1',
                       planId='PLAN', planRevision=1, inputDigest='digest-v1')
            try:
                start_run(conn, run, keys, timestamp(0))
                leased = queue.acquire(conn, 'G', 'old-worker', timestamp(1), timestamp(30))
                self.assertEqual(leased['targetKey'], keys[0])
            finally:
                conn.close()
            conn = queue.open_queue(path)
            try:
                process_reviewed_batch(
                    conn, 'G', 'new-worker', timestamp(31), timestamp(59), self.candidates,
                    {key: {'SPEC-V1'} for key in keys}, snapshot_id='S1', profile_id='P1',
                    input_digest='digest-v1', generator_id='generator', reviewer_id='reviewer',
                    find_duplicates=lambda candidate: [],
                    review=lambda candidate: dict(sideEffect=True, retention=True, conditionInversion=True),
                    clock=lambda: timestamp(32))
                with self.assertRaises(queue.QueueError):
                    queue.commit_item(conn, 'G', keys[0], 'old-worker', 'needs_review', timestamp(33))
                self.assertEqual(counts(conn, 'G')['byState'], {'needs_review': 2})
                self.assertEqual(conn.execute("SELECT result FROM exploration_attempt WHERE lease_token='old-worker'").fetchone()[0],
                                 'expired')
            finally:
                conn.close()

    def test_d04_d05_stimulus_only_and_invented_tbd_never_complete(self):
        conn, keys = self.setup_run(3)
        stimulus_only = pattern('OB-0')
        stimulus_only['expected'] = []
        tbd = pattern('OB-1')
        tbd.update(expectedOrigin='TBD', expected=[], limitations=['Specification undecided'])
        invented = pattern('OB-2')
        invented.update(expectedOrigin='TBD', limitations=['Specification undecided'])
        self.assertEqual(validate_structured_candidate(tbd, keys[1], {'SPEC-V1'}), [])
        self.assertTrue(validate_structured_candidate(stimulus_only, keys[0], {'SPEC-V1'}))
        self.assertTrue(validate_structured_candidate(invented, keys[2], {'SPEC-V1'}))
        self.batch(conn, keys, 'bad', lambda batch: dict(zip(keys, [[stimulus_only], [tbd], [invented]])),
                   max_attempts=1)
        result = counts(conn, 'G')
        self.assertEqual((result['targetsProcessed'], result['unprocessed'], result['humanApproved']), (0, 3, 0))
        self.assertEqual(result['byState'], {'failed': 3})

    def test_d06_separate_checkpoints_and_duplicate_checkpoint_rejected(self):
        key = target_key('OB-0', 'P1', 'v1')
        good = pattern('OB-0')
        good['expected'].append(dict(good['expected'][0], id='COUNT', timing='read edge',
                                     expected='occupancy decreases', observables=['occupancy']))
        self.assertEqual(validate_structured_candidate(good, key, {'SPEC-V1'}), [])
        bad = pattern('OB-0')
        bad['expected'].append(dict(bad['expected'][0], expected='occupancy decreases'))
        self.assertIn('expected contains duplicate IDs', validate_structured_candidate(bad, key, {'SPEC-V1'}))

    def test_ai8103_d08_wrong_evidence_or_context_cannot_publish(self):
        conn, keys = self.setup_run(1)
        wrong = pattern('OB-0')
        wrong['sourceAnchorRefs'] = ['SPEC-V0']
        with self.assertRaises(queue.QueueError):
            self.batch(conn, keys, 'stale', self.candidates, snapshot_id='S0')
        self.assertEqual(counts(conn, 'G')['byState'], {'queued': 1})
        self.batch(conn, keys, 'wrong-anchor', lambda batch: {keys[0]: [wrong]}, max_attempts=1)
        self.assertEqual(counts(conn, 'G')['byState'], {'failed': 1})

    def test_ai8104_d07_duplicates_and_independent_review_do_not_approve(self):
        conn, keys = self.setup_run(2)
        self.batch(conn, keys, 'reviewed-by-ai', self.candidates, find_duplicates=lambda candidate: ['PAT-9'])
        result = counts(conn, 'G')
        self.assertEqual((result['targetsProcessed'], result['humanApproved']), (2, 0))
        self.assertEqual(result['byState'], {'needs_review': 2})
        for row in conn.execute('SELECT output_json FROM exploration_item'):
            record = json.loads(row[0])['records'][0]
            self.assertEqual(record['duplicates'], ['PAT-9'])
            self.assertEqual(record['independent']['reviewer'], 'reviewer')
        queue.approve(conn, 'G', keys[0], timestamp(3))
        self.assertEqual(counts(conn, 'G')['humanApproved'], 1)

    def test_independent_rejection_and_self_review_cannot_complete(self):
        conn, keys = self.setup_run(1)
        with self.assertRaises(ValueError):
            self.batch(conn, keys, 'self', self.candidates, reviewer_id='generator')
        self.batch(conn, keys, 'reject', self.candidates, max_attempts=1,
                   review=lambda candidate: dict(sideEffect=False, retention=True, conditionInversion=True))
        self.assertEqual(counts(conn, 'G')['byState'], {'failed': 1})
        self.assertEqual(counts(conn, 'G')['humanApproved'], 0)


if __name__ == '__main__':
    unittest.main()
