from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exploration_queue as q
from ai_generation_queue import counts, process_reviewed_batch, process_window, start_run
from ai_verification_generation import target_key
from unit.test_ai_verification_generation import cand


def T(s):
    return '2026-01-01T00:%02d:%02dZ' % divmod(s, 60)


RUN = dict(runId='G', projectId='P', snapshotId='S1', profileId='P1', planId='PL', planRevision=1, inputDigest='d1')
KEYS = [target_key(f'OB-{i}', 'P1', 'v1') for i in range(120)]
ANCH = {k: {'A1'} for k in KEYS}


def good(keys):
    return {k: [cand(k)] for k in keys}


def options(**over):
    base = dict(snapshot_id='S1', profile_id='P1', input_digest='d1', generator_id='gen', reviewer_id='rev',
                find_duplicates=lambda c: [],
                review=lambda c: dict(sideEffect=True, retention=True, conditionInversion=True),
                clock=lambda: T(2), model_version='m1', prompt_version='p1')
    return dict(base, **over)


def process_batch(conn, run_id, token, now, lease_until, respond, anchors, **over):
    return process_reviewed_batch(conn, run_id, token, now, lease_until, respond, anchors, **options(**over))


def generation_worker(path, phase):
    """Run the public window entry in a separate process with a local fake provider."""
    conn = q.open_queue(path)
    try:
        if phase == 'crash':
            start_run(conn, RUN, KEYS, T(0))

            def interrupted_provider(keys):
                Path(str(path) + '.ready').write_text(str(len(keys)), encoding='utf8')
                time.sleep(60)
                return good(keys)

            process_batch(conn, 'G', 'crash', T(1), T(10), interrupted_provider, ANCH)
            return
        if phase == 'start':
            start_run(conn, RUN, KEYS, T(0))
        else:
            q.resume(conn, 'G', T(3))
        opts = options()
        opts.pop('clock')
        result = process_window(conn, 'G', 50 if phase == 'start' else 120, good, ANCH,
                                clock=lambda: T(2 if phase == 'start' else 4),
                                lease_deadline=lambda _: T(30), **opts)
        print(json.dumps(result))
    finally:
        conn.close()


class GenQueue(unittest.TestCase):
    def test_process_killed_during_provider_recovers_expired_leases(self):
        with TemporaryDirectory() as d:
            db = str(Path(d) / 'g.db')
            ready = Path(db + '.ready')
            worker = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--worker', db, 'crash'],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 15
                while not ready.exists() and worker.poll() is None and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists(), 'worker did not acquire leases')
                leased = int(ready.read_text(encoding='utf8'))
            finally:
                if worker.poll() is None:
                    worker.terminate()
                worker.communicate(timeout=10)
            conn = q.open_queue(db)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM exploration_item WHERE status='running'").fetchone()[0], leased)
            opts = options()
            opts.pop('clock')
            result = process_window(conn, 'G', 120, good, ANCH, clock=lambda: T(20),
                                    lease_deadline=lambda _: T(40), **opts)
            self.assertEqual((result['state'], result['counts']['targetsProcessed']), ('completed', 120))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_item').fetchone()[0], 120)
            conn.close()

    def test_window_pauses_at_exact_limit_and_resumes_from_disk(self):
        with TemporaryDirectory() as d:
            path = str(Path(d) / 'queue.db')
            conn = q.open_queue(path)
            start_run(conn, RUN, KEYS[:53], T(0))
            opts = options()
            clock = opts.pop('clock')
            result = process_window(conn, 'G', 50, good, ANCH, clock=clock, lease_deadline=lambda _: T(30), **opts)
            self.assertEqual((result['attempted'], result['state'], result['counts']['unprocessed']), (50, 'paused', 3))
            conn.close()
            conn = q.open_queue(path)
            q.resume(conn, 'G', T(3))
            result = process_window(conn, 'G', 50, good, ANCH, clock=lambda: T(4),
                                    lease_deadline=lambda _: T(30), **opts)
            self.assertEqual((result['attempted'], result['state'], result['counts']['unprocessed']), (3, 'completed', 0))
            conn.close()

    def test_provider_failure_requeues_and_empty_run_is_exhausted(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:1], T(0))
        def fail(keys):
            raise RuntimeError('private provider detail')
        process_batch(conn, 'G', 'failure', T(1), T(30), fail, ANCH)
        row = conn.execute('SELECT status FROM exploration_item').fetchone()
        self.assertEqual(row['status'], 'queued')
        with self.assertRaises(ValueError):
            process_batch(conn, 'G', 'bad', T(1), T(30), good, ANCH, limit=0)
        conn.close()
        conn = q.open_queue()
        start_run(conn, RUN, [], T(0))
        self.assertTrue(counts(conn, 'G')['enumerationComplete'])
        conn.close()

    def test_stop_after_50_resume_from_file_completes_120_without_double_count(self):
        with TemporaryDirectory() as d:
            db = str(Path(d) / 'g.db')
            def worker(phase):
                output = subprocess.check_output([sys.executable, '-B', str(Path(__file__).resolve()),
                                                  '--worker', db, phase], text=True)
                return json.loads(output)
            first = worker('start')
            self.assertEqual((first['state'], first['counts']['targetsProcessed'],
                              first['counts']['unprocessed']), ('paused', 50, 70))
            # The first worker has exited before a new interpreter opens the ledger.
            second = worker('resume')
            self.assertEqual((second['attempted'], second['state']), (70, 'completed'))
            conn = q.open_queue(db)
            c = counts(conn, 'G')
            self.assertEqual((c['targetsProcessed'], c['unprocessed'], c['partial'], c['humanApproved']), (120, 0, False, 0))
            self.assertEqual(conn.execute('SELECT MAX(attempts) FROM exploration_item').fetchone()[0], 1)
            conn.close()

    def test_killed_worker_lease_expires_and_late_commit_is_refused(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS, T(0))
        item = q.acquire(conn, 'G', 'dead', T(1), T(10))
        again = q.acquire(conn, 'G', 'live', T(20), T(40))
        self.assertEqual(again['targetKey'], item['targetKey'])
        self.assertEqual(again['attempt'], 2)
        with self.assertRaises(q.QueueError):
            q.commit_item(conn, 'G', item['targetKey'], 'dead', 'needs_review', T(21), '[]')
        q.commit_item(conn, 'G', again['targetKey'], 'live', 'needs_review', T(21), '[]')
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 1)

    def test_expired_lease_batch_is_requeued_by_next_process_batch(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS, T(0))
        for n in range(5):
            q.acquire(conn, 'G', f'dead{n}', T(1), T(10))
        got = process_batch(conn, 'G', 'new', T(20), T(40), good, ANCH)
        self.assertEqual(len(got), 5)
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 5)

    def test_missing_and_refused_retry_then_fail_after_max_attempts(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:2], T(0))
        k0, k1 = KEYS[:2]
        for n in range(3):
            process_batch(conn, 'G', f'x{n}', T(n + 1), T(30), lambda ks: {k0: {'refused': 'no'}}, ANCH)
        st = {r['target_key']: (r['status'], r['attempts']) for r in conn.execute('SELECT * FROM exploration_item')}
        self.assertEqual(st, {k0: ('failed', 3), k1: ('failed', 3)})
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 0)
        self.assertEqual(q.finalize(conn, 'G', T(9)), 'partial')

    def test_invalid_candidate_is_not_done_and_valid_one_is_needs_review(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:2], T(0))
        k0, k1 = KEYS[:2]
        process_batch(conn, 'G', 'y', T(1), T(30),
                      lambda ks: {k0: [cand(k0, expected=[], expectedOrigin='approved_spec')], k1: [cand(k1)]}, ANCH)
        st = {r['target_key']: r['status'] for r in conn.execute('SELECT * FROM exploration_item')}
        self.assertEqual(st[k1], 'needs_review')
        self.assertNotEqual(st[k0], 'needs_review')
        self.assertEqual(counts(conn, 'G')['humanApproved'], 0)

    def test_stale_snapshot_invalidates_queue_and_late_results_are_dropped(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS, T(0))
        process_batch(conn, 'G', 'a', T(1), T(30), good, ANCH)
        item = q.acquire(conn, 'G', 'inflight', T(2), T(30))
        self.assertEqual(q.mark_stale(conn, 'G', 'd2', T(3)), 120)
        with self.assertRaises(q.QueueError):
            q.commit_item(conn, 'G', item['targetKey'], 'inflight', 'needs_review', T(4), '[]')
        self.assertIsNone(q.acquire(conn, 'G', 'after', T(5), T(30)))
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 0)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM exploration_item').fetchone()[0], 120)

    def test_refusal_and_rejection_reasons_survive_retry(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:2], T(0))
        k0, k1 = KEYS[:2]
        review_fails = dict(sideEffect=False, retention=True, conditionInversion=True)
        process_reviewed_batch(conn, 'G', 'r', T(1), T(30), lambda ks: {k0: {'refused': 'policy'}, k1: [cand(k1)]},
                               ANCH, **options(review=lambda c: review_fails))
        details = {r['target_key']: json.loads(r['detail_json'])
                   for r in conn.execute('SELECT target_key, detail_json FROM exploration_attempt')}
        self.assertEqual(details[k0]['reason'], 'refused: policy')
        self.assertEqual(details[k1]['rejections'], [{'index': 0, 'reasons': ['independent review incomplete or rejected']}])
        self.assertEqual((details[k1]['candidatesGenerated'], details[k1]['modelVersion'], details[k1]['promptVersion']),
                         (1, 'm1', 'p1'))
        self.assertEqual({r['status'] for r in conn.execute('SELECT status FROM exploration_item')}, {'queued'})

    def test_provider_failure_is_recorded_and_retried(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:1], T(0))
        def fail(keys):
            raise RuntimeError('sensitive provider detail')
        process_reviewed_batch(conn, 'G', 'failure', T(1), T(30), fail, ANCH, **options())
        detail = json.loads(conn.execute('SELECT detail_json FROM exploration_attempt').fetchone()[0])
        self.assertEqual(detail['reason'], 'failed: provider request failed')
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 0)
        self.assertNotIn('sensitive', json.dumps(detail))

    def test_undetermined_independent_check_is_unknown_not_rejected(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:1], T(0))
        k0 = KEYS[0]
        review_unknown = dict(sideEffect=True, retention=None, conditionInversion=True)
        process_reviewed_batch(conn, 'G', 'u', T(1), T(30), lambda ks: {k0: [cand(k0)]}, ANCH,
                               **options(review=lambda c: review_unknown))
        details = {r['target_key']: json.loads(r['detail_json'])
                   for r in conn.execute('SELECT target_key, detail_json FROM exploration_attempt')}
        self.assertEqual(details[k0]['rejections'], [{'index': 0, 'reasons': ['independent check unknown']}])
        self.assertEqual(counts(conn, 'G')['targetsProcessed'], 0)

    def test_counts_report_generated_valid_and_approved_from_stored_data(self):
        conn = q.open_queue()
        start_run(conn, RUN, KEYS[:1], T(0))
        k0 = KEYS[0]
        process_reviewed_batch(conn, 'G', 'ok', T(1), T(30),
                               lambda ks: {k0: [cand(k0), cand(k0, observables=[])]}, ANCH, **options())
        c = counts(conn, 'G')
        self.assertEqual((c['candidatesGenerated'], c['candidatesValid'], c['targetsProcessed'], c['humanApproved']),
                         (2, 1, 1, 0))
        q.approve(conn, 'G', k0, T(3))
        c = counts(conn, 'G')
        self.assertEqual((c['targetsProcessed'], c['unprocessed'], c['humanApproved']), (1, 0, 1))


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--worker':
        generation_worker(sys.argv[2], sys.argv[3])
    else:
        unittest.main()
