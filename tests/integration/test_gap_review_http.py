"""#174 / D20 (GREV-D01, GREV-D03, mid-write failure): real fixture, real HTTP. A candidate gap cannot jump to resolved,
concurrent approvals leave exactly one winner (the late one gets 409), and a fault in the middle of a write leaves the
draft workspace exactly as it was."""
import json
import shutil
import sqlite3
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import gap_drafts
import model_loader
import reviews
import serve
from gap_policy_fixture import install_gap_policy
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_gap_draft_canonical_http import ANCHOR, CASE, EXPECTATION, canonical_digest


def workspace_dump(project):
    path = project / '.sael-workbench' / 'review.sqlite'
    if not path.exists():
        return None
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    try:
        has_table = db.execute("SELECT 1 FROM sqlite_master WHERE name='draft_revision'").fetchone()
        return (db.execute('PRAGMA user_version').fetchone()[0],
                sorted(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()),
                db.execute('SELECT * FROM draft_revision ORDER BY draft_id, revision').fetchall() if has_table else [])
    finally:
        db.close()


class GapReviewHttp(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'sync_fifo'
        shutil.copytree(ROOT / 'examples' / 'sync_fifo', self.project)
        install_gap_policy(self.project)
        self.start_server()

    def start_server(self):
        self.state = serve.State(SimpleNamespace(project=self.project, profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}, external_send_enabled=False))
        self.state.publish(model_loader.load(self.project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.project, server.state = self.project, self.state
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.server = server
        self.base = f'http://127.0.0.1:{server.server_port}'

    def restart_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.start_server()

    def call(self, path, body=None):
        headers = {'X-SAEL-Session': self.state.token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers.update({'Content-Type': 'application/json', 'Origin': self.base, 'X-SAEL-Confirm': 'yes'})
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers, method='POST' if data else 'GET'), timeout=30) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, json.loads(error.read() or b'{}')

    def snapshot(self):
        return self.state.versions[0].snapshot_id

    def gaps(self):
        status, listing = self.call('/api/v1/gaps?' + urlencode(dict(snapshot=self.snapshot(), start=0, size=100)))
        self.assertEqual(status, 200, listing)
        return listing

    def candidate_gap(self):
        preview = self.project / 'analysis' / 'interaction-preview.json'
        data = json.loads(preview.read_text(encoding='utf-8'))
        next(e for e in data['cases'][0]['expectations'] if e['id'] == 'E3')['value'] = ''   # a stated source, no stated value
        preview.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        for gap in self.gaps()['gaps']:
            status, view = self.call('/api/v1/gap-review?' + urlencode(dict(snapshot=self.snapshot(), gap=gap['id'])))
            if status == 200 and view['basis']['approvable'] is True and view['state']['review'] == 'candidate':
                return gap['id']
        self.fail('no approvable candidate gap in the edited fixture')

    def view(self, gap_id):
        status, view = self.call('/api/v1/gap-review?' + urlencode(dict(snapshot=self.snapshot(), gap=gap_id)))
        self.assertEqual(status, 200, view)
        return view

    def review(self, view, gap_id, action, identity, **changes):
        body = dict(id='GA-' + identity * 32, gapId=gap_id, expectedRevision=view['state']['revision'],
                    expectedDigest=view['state']['digest'], previousActionId=view['state']['head'],
                    snapshotId=self.snapshot(), profileId=self.state.versions[0].profile, action=action,
                    reason='reviewed', relatedRefs=[], actorId='reviewer', limitedScopeAcknowledged=True,
                    confirmedByUser=True)
        if action in ('recheck', 'resolve'):
            body['expectedCurrentDigest'] = view['currentDigest']
        return self.call('/api/v1/gap-review', dict(body, **changes))

    def test_gap_list_filters_by_code_and_search_text_and_rejects_malformed_filters(self):
        self.candidate_gap()
        listing = self.gaps()
        self.assertTrue(listing['gaps'], 'fixture must provide at least one gap')
        target = listing['gaps'][0]
        expected = [g['id'] for g in listing['gaps'] if g['code'] == target['code']]
        status, by_code = self.call('/api/v1/gaps?' + urlencode(dict(
            snapshot=self.snapshot(), start=0, size=100, code=target['code'])))
        self.assertEqual(status, 200, by_code)
        self.assertEqual(sorted(g['id'] for g in by_code['gaps']), sorted(expected))
        status, by_text = self.call('/api/v1/gaps?' + urlencode(dict(
            snapshot=self.snapshot(), start=0, size=100, q=target['id'].upper())))
        self.assertEqual(status, 200, by_text)
        self.assertEqual([g['id'] for g in by_text['gaps']], [target['id']])
        status, rejected = self.call('/api/v1/gaps?' + urlencode(dict(
            snapshot=self.snapshot(), start=0, size=100, code='Bad Code')))
        self.assertEqual(status, 400, rejected)

    def test_gap_list_filters_by_review_state_and_assignee_and_reports_candidate_counts(self):
        gap_id = self.candidate_gap()
        status, before = self.call('/api/v1/gaps?' + urlencode(dict(snapshot=self.snapshot(), start=0, size=100)))
        self.assertEqual(before['candidate'], before['total'])
        self.assertEqual(before['undecided'], 0)
        self.assertEqual(self.review(self.view(gap_id), gap_id, 'confirm', 'A')[0], 200)
        query = dict(snapshot=self.snapshot(), start=0, size=100)
        status, confirmed = self.call('/api/v1/gaps?' + urlencode(dict(query, state='confirmed')))
        self.assertEqual(status, 200, confirmed)
        self.assertEqual([g['id'] for g in confirmed['gaps']], [gap_id])
        status, candidates = self.call('/api/v1/gaps?' + urlencode(dict(query, state='candidate')))
        self.assertNotIn(gap_id, [g['id'] for g in candidates['gaps']])
        status, by_actor = self.call('/api/v1/gaps?' + urlencode(dict(query, assignee='reviewer')))
        self.assertEqual([g['id'] for g in by_actor['gaps']], [gap_id])
        status, nobody = self.call('/api/v1/gaps?' + urlencode(dict(query, assignee='nobody')))
        self.assertEqual(nobody['gaps'], [])
        status, rejected = self.call('/api/v1/gaps?' + urlencode(dict(query, state='done')))
        self.assertEqual(status, 400, rejected)

    def test_missing_local_policy_refuses_review_without_writing(self):
        gap_id = self.candidate_gap()
        (self.project / '.sael/human-review-policy.json').unlink()
        before = workspace_dump(self.project)
        self.assertEqual(self.review(self.view(gap_id), gap_id, 'confirm', 'A')[0], 403)
        self.assertEqual(workspace_dump(self.project), before)

    def test_a_candidate_cannot_go_straight_to_resolved(self):
        gap_id = self.candidate_gap()
        before = canonical_digest(self.project)
        self.assertNotIn('resolve', self.view(gap_id)['actions'])
        # accept_risk is refused for a candidate but creates the journal row, so the resolve below reaches the
        # state machine instead of being turned away only because no review exists yet.
        self.assertEqual(self.review(self.view(gap_id), gap_id, 'accept_risk', 'A')[0], 422)
        for identity, action in (('B', 'resolve'), ('C', 'recheck')):
            with self.subTest(action):
                status, refused = self.review(self.view(gap_id), gap_id, action, identity)
                self.assertIn(status, (409, 422), refused)
        after = self.view(gap_id)
        self.assertEqual((after['state']['review'], after['state']['disposition'], after['state']['head']),
                         ('candidate', 'open', None))
        self.assertEqual(list(after['state']['history']), [])
        listing = self.gaps()
        self.assertEqual((listing['resolved'], listing['confirmed']), (0, 0))
        self.assertEqual(canonical_digest(self.project), before)
        # control: the same gap does confirm, but confirmed-and-open still cannot resolve without a recheck
        status, confirmed = self.review(after, gap_id, 'confirm', 'D')
        self.assertEqual((status, confirmed['applied']), (200, True), confirmed)
        self.assertNotIn('resolve', self.view(gap_id)['actions'])
        self.assertIn(self.review(self.view(gap_id), gap_id, 'resolve', 'E')[0], (409, 422))
        self.assertEqual(self.view(gap_id)['state']['disposition'], 'open')

    def test_concurrent_approvals_leave_one_winner_and_the_late_one_gets_409(self):
        gap_id = self.candidate_gap()
        view = self.view(gap_id)
        gate = Barrier(2)
        results = {}

        def attempt(identity):
            gate.wait(10)
            results[identity] = self.review(view, gap_id, 'confirm', identity)

        threads = [Thread(target=attempt, args=(identity,)) for identity in ('A', 'B')]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertEqual(sorted(status for status, _ in results.values()), [200, 409], results)
        winner = next(i for i, (status, _) in results.items() if status == 200)
        final = self.view(gap_id)
        self.assertEqual((final['state']['review'], final['state']['head']), ('confirmed', 'GA-' + winner * 32))
        self.assertEqual(list(final['state']['history']), ['GA-' + winner * 32])

    def approve_link(self, trace_id):
        model = self.state.versions[0]
        state = reviews.describe(model, model.records[trace_id])
        return self.call('/api/v1/reviews', dict(profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=trace_id,
                                                 targetDigest=state['targetDigest'], decision='approved', reason='reviewed link'))

    def test_one_gap_fans_out_to_several_obligations_and_patterns_and_a_real_approval_moves_only_its_own_axis(self):
        gap_id = self.candidate_gap()
        down = self.view(gap_id)['downstream']
        self.assertEqual(down['requirements'], ['REQ-FIFO-007'])
        self.assertGreater(len(down['obligations']), 1)
        self.assertGreater(len(down['patterns']), 1)
        self.assertEqual((down['rtl']['status'], down['verification']['status'], down['executed']),
                         ('candidate_only', 'candidate_only', 'not_assessed'))
        status, approved = self.approve_link(down['rtl']['candidateLinks'][0])
        self.assertEqual(status, 200, approved)
        after = self.view(gap_id)
        self.assertEqual((after['downstream']['rtl']['status'], after['downstream']['rtl']['approvedLinks']),
                         ('approved', down['rtl']['candidateLinks']))
        self.assertEqual((after['downstream']['verification']['status'], after['downstream']['executed']),
                         ('candidate_only', 'not_assessed'))
        self.assertEqual(after['state']['review'], 'candidate')                       # approving a link does not touch the gap

    def test_a_resolved_archived_gap_keeps_rtl_and_verification_unapproved_and_never_passes(self):
        preview = self.project / 'analysis' / 'interaction-preview.json'
        original = json.loads(preview.read_text(encoding='utf-8'))
        gap_id = self.candidate_gap()
        self.assertEqual(self.review(self.view(gap_id), gap_id, 'confirm', 'A')[0], 200)
        preview.write_text(json.dumps(original, ensure_ascii=False, indent=2), encoding='utf-8')
        self.state.publish(model_loader.load(self.project))                           # the diagnostic is gone: the gap is archived
        archived = self.view(gap_id)
        self.assertTrue(archived['gap']['archived'])
        for identity, action in (('B', 'recheck'), ('C', 'resolve')):
            view = self.view(gap_id)
            status, done = self.review(view, gap_id, action, identity, expectedCurrentDigest=view['recheck']['digest'])
            self.assertEqual(status, 200, done)
        resolved = self.view(gap_id)
        self.assertEqual(resolved['state']['disposition'], 'resolved')
        down = resolved['downstream']
        self.assertEqual(down['requirements'], ['REQ-FIFO-007'])
        self.assertEqual((down['rtl']['approvedLinks'], down['verification']['approvedLinks']), ([], []))
        self.assertEqual((down['rtl']['status'], down['verification']['status'], down['executed']),
                         ('candidate_only', 'candidate_only', 'not_assessed'))

    def draft_body(self, ctx, **changes):
        base = dict(expectedSnapshotId=ctx['snapshotId'], profileId=ctx['profileId'], previewDigest=ctx['previewDigest'],
                    caseId=CASE, expectationId=EXPECTATION, anchorId=ANCHOR, draftId=None, expectedRevision=0,
                    requestId='a' * 32, replacement=ctx['anchors'][ANCHOR]['text'] + ' (draft)', reason='clarify')
        return dict(base, **changes)

    def draft_context(self):
        status, ctx = self.call('/api/v1/gap-drafts?' + urlencode(dict(snapshot=self.snapshot(), case=CASE,
                                                                       expectation=EXPECTATION)))
        self.assertEqual(status, 200, ctx)
        return ctx

    def fail_in_transaction(self):
        real, calls = gap_drafts._json, []

        def flaky(value):
            calls.append(1)
            if len(calls) == 2:      # the first call digests the request; the second builds the row inside the transaction
                raise sqlite3.OperationalError('disk I/O error')
            return real(value)
        return patch.object(gap_drafts, '_json', flaky)

    def test_a_fault_while_appending_a_revision_leaves_the_workspace_as_it_was(self):
        ctx = self.draft_context()
        status, saved = self.call('/api/v1/gap-drafts', self.draft_body(ctx))
        self.assertEqual(status, 200, saved)
        before, canonical = workspace_dump(self.project), canonical_digest(self.project)
        update = self.draft_body(ctx, draftId=saved['draftId'], expectedRevision=1, requestId='b' * 32, replacement='second')
        with self.fail_in_transaction():
            status, failed = self.call('/api/v1/gap-drafts', update)
        self.assertEqual(status, 503, failed)
        self.assertEqual(workspace_dump(self.project), before)
        self.assertEqual(canonical_digest(self.project), canonical)
        status, retried = self.call('/api/v1/gap-drafts', update)           # nothing half-saved blocks the retry
        self.assertEqual((status, retried['revision']), (200, 2), retried)

    def test_a_fault_during_the_first_save_leaves_no_half_initialised_workspace(self):
        ctx = self.draft_context()
        canonical = canonical_digest(self.project)
        with self.fail_in_transaction():
            status, failed = self.call('/api/v1/gap-drafts', self.draft_body(ctx))
        self.assertEqual(status, 503, failed)
        self.assertEqual(canonical_digest(self.project), canonical)
        self.assertEqual(self.draft_context()['draftCount'], 0)             # reading still works
        status, retried = self.call('/api/v1/gap-drafts', self.draft_body(ctx))
        self.assertEqual(status, 200, retried)
        self.assertEqual(retried['revision'], 1)
        self.assertEqual(self.draft_context()['draftCount'], 1)

    def test_after_a_fault_and_restart_the_draft_and_canonical_files_are_unchanged(self):
        ctx = self.draft_context()
        status, saved = self.call('/api/v1/gap-drafts', self.draft_body(ctx))
        self.assertEqual(status, 200, saved)
        before, canonical = workspace_dump(self.project), canonical_digest(self.project)
        update = self.draft_body(ctx, draftId=saved['draftId'], expectedRevision=1, requestId='b' * 32, replacement='second')
        with self.fail_in_transaction():
            status, failed = self.call('/api/v1/gap-drafts', update)
        self.assertEqual(status, 503, failed)
        self.restart_server()
        self.assertEqual(workspace_dump(self.project), before)
        self.assertEqual(canonical_digest(self.project), canonical)
        self.assertEqual(self.draft_context()['draftCount'], 1)
        status, retried = self.call('/api/v1/gap-drafts', update)
        self.assertEqual((status, retried['revision']), (200, 2), retried)


if __name__ == '__main__':
    unittest.main()
