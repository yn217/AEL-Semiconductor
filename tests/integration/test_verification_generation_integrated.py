import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import exploration_queue as q
from ai_generation_queue import start_run, process_reviewed_batch, counts
from ai_verification_generation import target_key
from ai_verification_generation_model import generation_request_for
from verification_discovery_ledger import (assessment_matrix, review_matrix, coverage_axes,
                                            split_range, LedgerError)
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unit.test_generation_persistence import structured_candidate as cand
from unit.test_ai_generation_queue import RUN, T


class GenerationIntegrationTest(unittest.TestCase):
    def test_reviewed_generation_restarts_after_partial_registration_and_50_targets(self):
        keys = [target_key('OB-%s' % i, 'P1', 'v1') for i in range(120)]
        anchors = {key: {'A1'} for key in keys}
        options = dict(snapshot_id='S1', profile_id='P1', input_digest='d1', generator_id='gen',
                       reviewer_id='review', find_duplicates=lambda c: [],
                       review=lambda c: dict(sideEffect=True, retention=True, conditionInversion=True),
                       clock=lambda: T(2), model_version='m1', prompt_version='p1')
        respond = lambda ks: {key: [cand(key)] for key in ks}
        with TemporaryDirectory() as temp:
            path = str(Path(temp) / 'queue.sqlite')
            conn = q.open_queue(path)
            save_page = q.save_page
            def interrupt(*args, **kwargs):
                if args[2] == '25':
                    raise RuntimeError('stop')
                return save_page(*args, **kwargs)
            with patch.object(q, 'save_page', side_effect=interrupt), self.assertRaises(RuntimeError):
                start_run(conn, RUN, keys, T(0), page_size=25)
            conn.close()
            conn = q.open_queue(path)
            start_run(conn, RUN, keys, T(0), page_size=25)
            for i in range(10):
                process_reviewed_batch(conn, 'G', 'first%d' % i, T(1), T(30), respond, anchors, **options)
            self.assertEqual(counts(conn, 'G')['targetsProcessed'], 50)
            conn.close()
            conn = q.open_queue(path)
            try:
                with self.assertRaises(q.QueueError):
                    start_run(conn, RUN, list(reversed(keys)), T(3))
                start_run(conn, RUN, keys, T(3))
                options['clock'] = lambda: T(4)
                i = 0
                while process_reviewed_batch(conn, 'G', 'rest%d' % i, T(3), T(30), respond, anchors, **options):
                    i += 1
                self.assertEqual((counts(conn, 'G')['targetsProcessed'], counts(conn, 'G')['humanApproved']), (120, 0))
                self.assertEqual(conn.execute('SELECT MAX(attempts) FROM exploration_item').fetchone()[0], 1)
                q.mark_stale(conn, 'G', 'new-digest', T(5))
                with self.assertRaises(q.QueueError):
                    start_run(conn, RUN, keys, T(5))
                self.assertEqual(counts(conn, 'G')['targetsProcessed'], 0)
            finally:
                conn.close()

    def test_partial_reviewed_batch_and_stale_context(self):
        conn = q.open_queue()
        self.addCleanup(conn.close)
        keys = [target_key('OB-%s' % i, 'P1', 'v1') for i in range(5)]
        start_run(conn, RUN, keys, T(0))
        options = dict(snapshot_id='S1', profile_id='P1', input_digest='d1', generator_id='gen',
                       reviewer_id='review', find_duplicates=lambda c: ['existing'],
                       review=lambda c: dict(sideEffect=True, retention=True, conditionInversion=True),
                       clock=lambda: T(2), model_version='m1', prompt_version='p1')
        respond = lambda ks: {k: [cand(k)] for k in ks[:3]}
        with self.assertRaises(q.QueueError):
            process_reviewed_batch(conn, 'G', 'bad', T(1), T(30), respond, {}, **(options | {'snapshot_id': 'S2'}))
        process_reviewed_batch(conn, 'G', 'a', T(1), T(30), respond, {k: {'A1'} for k in keys}, **options)
        self.assertEqual((counts(conn, 'G')['targetsProcessed'], counts(conn, 'G')['unprocessed']), (3, 2))
        row = conn.execute("SELECT output_json FROM exploration_item WHERE status='needs_review'").fetchone()
        record = json.loads(row[0])['records'][0]
        self.assertEqual(record['duplicates'], ['existing'])
        self.assertTrue(record['independent']['checks']['retention'])
        self.assertEqual(counts(conn, 'G')['humanApproved'], 0)

    def test_scope_and_reference_gates(self):
        target = dict(key=('OB-1', 'P1', None, None, 1), state='generatable')
        kw = dict(requirement_refs=['REQ-1'], approved_anchors=['A1'],
                  context_manifest_ref='CTX-1', method_candidates=['simulation'])
        self.assertEqual(generation_request_for(target, **kw)['status'], 'ready')
        self.assertEqual(generation_request_for(target, **(kw | {'approved_anchors': []}))['status'], 'needs_input')
        self.assertEqual(generation_request_for(target | {'state': 'spec_undecided'}, **kw)['status'], 'needs_input')

    def test_fixed_denominators_and_independent_rules(self):
        matrix = assessment_matrix([('R', 'A')], ['P'], [])
        self.assertEqual(len(matrix), 17)
        self.assertTrue(all(row['state'] == 'not_assessed' for row in matrix))
        rows = review_matrix(['t'], ['hold', 'reset'], {'t': {'hold': 'finding'}}, {}, 'a', 'b')
        self.assertEqual([(r['ruleId'], r['status']) for r in rows], [('hold', 'finding'), ('reset', 'not_run')])
        with self.assertRaises(LedgerError):
            review_matrix(['t'], ['hold'], {}, {}, 'a', 'a')
        self.assertIsNone(coverage_axes(target_total=0, processed=0)['processed']['rate'])
        self.assertEqual(split_range(0, 10**18), [0, 1, 10**18 - 1, 10**18])
