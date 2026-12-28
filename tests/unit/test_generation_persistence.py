"""Durable strict generation attempts and bounded batches."""
import json
import unittest

import exploration_queue as q
from ai_generation_queue import counts, process_reviewed_batch, start_run
from ai_verification_generation import target_key


def structured_candidate(key):
    obligation, profile = json.loads(key)[:2]
    return dict(title='Boundary check', kind='VerificationPattern', requirements=['REQ-1'],
                viewpoints=['BND'], profiles=[profile], method='simulation',
                preconditions=[dict(id='PRE-1', text='Queue full')],
                stimulus=[dict(id='ST-1', event='sample edge', repeat=1, action='request write')],
                expected=[dict(id='CP-1', stimulusRef='ST-1', timing='next sample',
                               expected='write rejected', observables=['write accepted'],
                               obligationRefs=[obligation])],
                observables=['write accepted'], obligationRefs=[obligation], limitations=[],
                sourceAnchorRefs=['A1'], expectedOrigin='approved_spec', detectionRationale='Reject full writes')


class PersistenceTest(unittest.TestCase):
    def test_attempt_details_survive_retry_and_budget(self):
        conn = q.open_queue()
        self.addCleanup(conn.close)
        keys = [target_key('OB-1', 'P1', 'v1'), target_key('OB-2', 'P1', 'v1')]
        run = dict(runId='G', projectId='P', snapshotId='S1', profileId='P1',
                   planId='PL', planRevision=1, inputDigest='d1')
        t = lambda n: '2026-01-01T00:00:%02dZ' % n
        start_run(conn, run, keys, t(0))
        options = dict(snapshot_id='S1', profile_id='P1', input_digest='d1', generator_id='gen',
                       reviewer_id='rev', find_duplicates=lambda c: [],
                       review=lambda c: dict(sideEffect=True, retention=True, conditionInversion=True),
                       clock=lambda: t(2), model_version='model-v1', prompt_version='prompt-v1')
        anchors = {k: {'A1'} for k in keys}
        self.assertEqual(process_reviewed_batch(conn, 'G', 'zero', t(1), t(30),
                                                lambda ks: {}, anchors, batch_budget=0, **options), [])
        process_reviewed_batch(conn, 'G', 'bad', t(1), t(30),
                               lambda ks: {ks[0]: [dict(expectedOrigin='approved_spec')]},
                               anchors, batch_budget=1, **options)
        process_reviewed_batch(conn, 'G', 'good', t(1), t(30),
                               lambda ks: {k: [structured_candidate(k)] for k in ks}, anchors, **options)
        details = [json.loads(r[0]) for r in conn.execute(
            'SELECT detail_json FROM exploration_attempt ORDER BY target_key, attempt_no')]
        self.assertEqual(len(details), 3)
        self.assertTrue(details[0]['diagnostics'])
        self.assertEqual(details[0]['modelVersion'], 'model-v1')
        self.assertEqual(details[1]['validCandidates'], 1)
        self.assertEqual(counts(conn, 'G')['generatedCandidates'], 3)
        self.assertEqual(counts(conn, 'G')['validCandidates'], 2)
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 2)
        q.approve(conn, 'G', keys[0], t(3))
        self.assertEqual(counts(conn, 'G')['humanApproved'], 1)


if __name__ == '__main__':
    unittest.main()
