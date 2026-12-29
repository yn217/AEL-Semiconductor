"""#174 / D20 (REM-027, GREV-AT-03/04, GREV-D04/D07): a Gap draft never changes the canonical project, a snapshot
change forces an explicit re-review, and a failed save leaves the workspace as it was. Real fixture, real HTTP."""
import hashlib
import json
import shutil
import sys
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

CASE, EXPECTATION, ANCHOR = 'OPC-FIFO-01', 'E0', 'ANC-SPEC-003-A'


def canonical_digest(root):
    """sha256 over every project file except the draft workspace itself."""
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob('*') if p.is_file() and '.sael-workbench' not in p.relative_to(root).parts):
        digest.update(path.relative_to(root).as_posix().encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


class GapDraftCanonical(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'sync_fifo'
        shutil.copytree(ROOT / 'examples' / 'sync_fifo', self.project)
        self.state = serve.State(SimpleNamespace(project=self.project, profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}, external_send_enabled=False))
        self.state.publish(model_loader.load(self.project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.project, self.server.state = self.project, self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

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

    def context(self):
        snapshot = self.state.versions[0].snapshot_id
        return self.call('/api/v1/gap-drafts?' + urlencode(dict(snapshot=snapshot, case=CASE, expectation=EXPECTATION)))

    def body(self, ctx, **changes):
        base = dict(expectedSnapshotId=ctx['snapshotId'], profileId=ctx['profileId'], previewDigest=ctx['previewDigest'],
                    caseId=CASE, expectationId=EXPECTATION, anchorId=ANCHOR, draftId=None, expectedRevision=0,
                    requestId='a' * 32, replacement=ctx['anchors'][ANCHOR]['text'] + ' (draft)', reason='clarify')
        return dict(base, **changes)

    def test_draft_work_endpoint_is_bound_to_current_revision_and_profile(self):
        from jsonschema import Draft202012Validator
        _, ctx = self.context()
        _, draft = self.call('/api/v1/gap-drafts', self.body(ctx))
        params = dict(snapshot=ctx['snapshotId'], profile=ctx['profileId'], case=CASE, expectation=EXPECTATION,
                      draft=draft['draftId'], revision='1', offset='0')
        def fetch(**changes):
            return self.call('/api/v1/gap-draft-work?' + urlencode(dict(params, **changes)))
        status, page = fetch()
        self.assertEqual(status, 200, page)
        contract = json.loads((ROOT / 'contracts/api/openapi.json').read_text(encoding='utf8'))
        schema = contract['paths']['/api/v1/gap-draft-work']['get']['responses']['200']['content']['application/json']['schema']
        Draft202012Validator(schema).validate(page)
        self.assertEqual((page['anchorId'], page['draftId'], page['revision']), (ANCHOR, draft['draftId'], 1))
        if page['items']:
            status, nested = fetch(requirement=page['items'][0]['requirementId'], collection='obligations')
            self.assertEqual(status, 200, nested)
            Draft202012Validator(schema).validate(nested)
            self.assertEqual(nested['collection'], 'obligations')
        self.assertEqual(fetch(requirement='UNRELATED', collection='patterns')[0], 400)
        self.assertEqual(fetch(profile='other')[0], 409)
        self.assertEqual(fetch(revision='2')[0], 409)
        self.assertEqual(fetch(offset='-1')[0], 400)

    def test_saving_a_draft_changes_nothing_canonical_and_a_failed_save_changes_nothing_at_all(self):
        status, ctx = self.context()
        self.assertEqual(status, 200, ctx)
        self.assertIn(ANCHOR, ctx['anchors'])
        before, snapshot = canonical_digest(self.project), self.state.versions[0].snapshot_id
        status, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        self.assertEqual((status, saved['status'], saved['revision']), (200, 'draft', 1), saved)
        self.assertEqual(canonical_digest(self.project), before)                       # canonical files byte-identical
        self.assertEqual(model_loader.load(self.project).snapshot_id, snapshot)        # and the snapshot did not move
        self.assertTrue((self.project / '.sael-workbench' / 'review.sqlite').exists()) # the draft lives only in the workspace
        count = self.context()[1]['draftCount']
        self.assertEqual(count, 1)
        failures = (
            self.body(ctx, expectedSnapshotId='0' * 64),                               # stale base -> 409
            self.body(ctx, previewDigest='f' * 64, requestId='b' * 32),                # changed preview -> 409
            self.body(ctx, draftId=saved['draftId'], expectedRevision=0, requestId='c' * 32),  # stale revision -> 409
        )
        for bad in failures:
            with self.subTest(bad=bad):
                self.assertEqual(self.call('/api/v1/gap-drafts', bad)[0], 409)
        for bad in (self.body(ctx, anchorId='ANC-NOPE', requestId='d' * 32),           # unresolved anchor
                    self.body(ctx, replacement=ctx['anchors'][ANCHOR]['text'], requestId='e' * 32),   # no change
                    self.body(ctx, reason='  ', requestId='f' * 32)):
            with self.subTest(bad=bad):
                self.assertEqual(self.call('/api/v1/gap-drafts', bad)[0], 422)
        self.assertEqual(canonical_digest(self.project), before)
        self.assertEqual(self.context()[1]['draftCount'], count)                       # no half-saved revision
        self.assertEqual(self.call('/api/v1/gap-drafts', self.body(ctx))[1], saved)    # replay is idempotent

    def test_a_changed_snapshot_makes_the_old_draft_need_an_explicit_rebase(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        spec = self.project / 'specs' / 'fifo.md'
        original = spec.read_text(encoding='utf-8')
        anchor_text = ctx['anchors'][ANCHOR]['text']
        self.assertEqual(original.count(anchor_text), 1)
        spec.write_text(original.replace(anchor_text, '変更された仕様本文。', 1), encoding='utf-8')
        edited = canonical_digest(self.project)
        status, _ = self.call('/api/v1/gap-drafts', self.body(ctx, requestId='7' * 32))   # old snapshot id, new project state
        self.assertEqual(status, 409)                                                  # the stale snapshot is refused
        # A retry of the originally successful request must not look current.
        status, replay = self.call('/api/v1/gap-drafts', self.body(ctx))
        self.assertEqual((status, replay['message']), (409, 'Snapshot or preview changed'))
        self.assertEqual(canonical_digest(self.project), edited)
        self.assertEqual(self.context()[0], 200)
        self.assertNotEqual(model_loader.load(self.project).snapshot_id, ctx['snapshotId'])
        update = self.body(ctx, draftId=saved['draftId'], expectedRevision=1, requestId='9' * 32, replacement='second')
        update.update(expectedSnapshotId=model_loader.load(self.project).snapshot_id)
        # The source text changed under the anchor, so the anchor is no longer resolved on the new snapshot: the draft can be
        # neither carried over silently nor rebased onto it until the anchor is re-reviewed (rebase success is in test_gap_drafts).
        for body in (update, dict(update, rebase=True, requestId='8' * 32)):
            status, result = self.call('/api/v1/gap-drafts', body)
            self.assertEqual((status, result['message']), (422, 'Resolved anchor and changed text required'), result)
        self.assertEqual(canonical_digest(self.project), edited)                       # still nothing canonical written by drafts
        status, listing = self.call('/api/v1/gap-drafts?' + urlencode(dict(
            snapshot=ctx['snapshotId'], case=CASE, expectation=EXPECTATION, draft=saved['draftId'])))
        self.assertEqual(status, 200, listing)                                         # the old revision is intact, not rewritten
        self.assertEqual([row['revision'] for row in listing['history']], [1])


    def test_external_edit_during_save_rolls_back_the_draft(self):
        import sael.analysis.gap_drafts as drafts
        _, ctx = self.context()
        preview = self.project / 'analysis' / 'interaction-preview.json'
        original_json = drafts._json
        def edit_before_insert(value):
            if isinstance(value, dict) and value.get('status') == 'draft':
                data = json.loads(preview.read_text(encoding='utf-8'))
                data['title'] += ' (external edit)'
                preview.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
            return original_json(value)
        with patch.object(drafts, '_json', side_effect=edit_before_insert):
            status, result = self.call('/api/v1/gap-drafts', self.body(ctx))
        self.assertEqual((status, result['message']), (409, 'Snapshot or preview changed'), result)
        status, fresh = self.context()
        self.assertEqual(status, 200, fresh)
        self.assertNotEqual(fresh['previewDigest'], ctx['previewDigest'])
        self.assertEqual(fresh['draftCount'], 0)
        status, saved = self.call('/api/v1/gap-drafts', self.body(fresh))
        self.assertEqual((status, saved['revision']), (200, 1), saved)

    def test_a_changed_base_with_a_still_resolved_anchor_needs_an_explicit_rebase(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        preview = self.project / 'analysis' / 'interaction-preview.json'
        data = json.loads(preview.read_text(encoding='utf-8'))
        data['title'] = data['title'] + ' (revised)'                                   # the preview changes, the anchor text does not
        preview.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        status, fresh = self.context()
        self.assertEqual(status, 200, fresh)
        self.assertNotEqual(fresh['previewDigest'], ctx['previewDigest'])
        self.assertEqual(fresh['anchors'][ANCHOR]['text'], ctx['anchors'][ANCHOR]['text'])
        edited = canonical_digest(self.project)
        update = self.body(fresh, draftId=saved['draftId'], expectedRevision=1, requestId='6' * 32, replacement='second')
        status, refused = self.call('/api/v1/gap-drafts', update)                       # same anchor, new base, no rebase flag
        self.assertEqual((status, refused['message']), (409, 'Explicit rebase required for changed base'), refused)
        status, rebased = self.call('/api/v1/gap-drafts', dict(update, rebase=True, requestId='5' * 32))
        self.assertEqual(status, 200, rebased)
        self.assertEqual((rebased['revision'], rebased['rebasedFromRevision'], rebased['previewDigest']),
                         (2, 1, fresh['previewDigest']))
        self.assertEqual(canonical_digest(self.project), edited)                       # drafts wrote nothing canonical
        _, history = self.call('/api/v1/gap-drafts?' + urlencode(dict(snapshot=fresh['snapshotId'], case=CASE,
            expectation=EXPECTATION, draft=saved['draftId'])))
        self.assertEqual(sorted(row['revision'] for row in history['history']), [1, 2])  # history kept, nothing overwritten

    def recheck_body(self, saved, **changes):
        base = dict(caseId=CASE, expectationId=EXPECTATION, draftId=saved['draftId'], expectedRevision=saved['revision'],
                    expectedSnapshotId=self.state.versions[0].snapshot_id, profileId=saved['profileId'],
                    requestId='1' * 32, reason='checked impact')
        return dict(base, **changes)

    def rechecks(self, ctx, saved):
        return self.call('/api/v1/gap-drafts?' + urlencode(dict(snapshot=ctx['snapshotId'], case=CASE,
            expectation=EXPECTATION, draft=saved['draftId'], rechecks='1')))

    def test_draft_impact_then_recheck_is_recorded_over_http_without_touching_canonical_files(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        before = canonical_digest(self.project)
        status, packet = self.call('/api/v1/gap-drafts?' + urlencode(dict(snapshot=ctx['snapshotId'], case=CASE,
            expectation=EXPECTATION, draft=saved['draftId'], export='1')))
        self.assertEqual(status, 200, packet)
        self.assertEqual((packet['impact']['impactType'], packet['impact']['executed']), ('candidate', 'not_assessed'))
        self.assertEqual(self.rechecks(ctx, saved), (200, dict(rechecks=[])))
        status, record = self.call('/api/v1/gap-draft-rechecks', self.recheck_body(saved))
        self.assertEqual(status, 200, record)
        self.assertEqual((record['outcome'], record['gapResolved'], record['revision']), ('current', False, 1))
        self.assertEqual(record['impact'], packet['impact'])
        self.assertEqual(self.call('/api/v1/gap-draft-rechecks', self.recheck_body(saved)), (200, record))  # replay
        self.assertEqual(self.rechecks(ctx, saved), (200, dict(rechecks=[record])))
        self.assertEqual(canonical_digest(self.project), before)

    def test_recheck_after_the_base_changed_is_recorded_as_stale(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        preview = self.project / 'analysis' / 'interaction-preview.json'
        data = json.loads(preview.read_text(encoding='utf-8'))
        data['title'] = data['title'] + ' (revised)'
        preview.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        edited = canonical_digest(self.project)
        current = model_loader.load(self.project).snapshot_id
        status, record = self.call('/api/v1/gap-draft-rechecks', self.recheck_body(saved, expectedSnapshotId=current))
        self.assertEqual(status, 200, record)
        self.assertEqual((record['outcome'], record['impact'], record['gapResolved']), ('stale', None, False))
        self.assertEqual(record['conflict'], 'Draft basis changed')
        self.assertEqual(record['snapshotId'], current)
        self.assertIsNotNone(record['currentImpact'])
        self.assertEqual(record['currentImpact']['impactType'], 'candidate')
        self.assertEqual(canonical_digest(self.project), edited)
        self.assertEqual(self.rechecks(ctx, saved)[1]['rechecks'], [record])

    def test_recheck_with_a_stale_expected_snapshot_or_profile_is_refused_and_records_nothing(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        for bad in (self.recheck_body(saved, expectedSnapshotId='0' * 64, requestId='7' * 32),
                    self.recheck_body(saved, profileId='other', requestId='8' * 32)):
            with self.subTest(bad=sorted(set(bad) - {'caseId'})):
                status, body = self.call('/api/v1/gap-draft-rechecks', bad)
                self.assertEqual((status, body['message']), (409, 'Snapshot or profile changed'))
        self.assertEqual(self.rechecks(ctx, saved)[1]['rechecks'], [])

    def test_invalid_recheck_requests_are_refused_and_record_nothing(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        ok = self.call('/api/v1/gap-draft-rechecks', self.recheck_body(saved))
        self.assertEqual(ok[0], 200, ok)
        before = canonical_digest(self.project)
        cases = {
            'unknown revision': (self.recheck_body(saved, expectedRevision=9, requestId='2' * 32), 422),
            'unknown draft': (self.recheck_body(saved, draftId='GDR-' + 'B' * 32, requestId='3' * 32), 422),
            'blank reason': (self.recheck_body(saved, reason='  ', requestId='4' * 32), 422),
            'bad request id': (self.recheck_body(saved, requestId='nope'), 422),
            'extra field': (dict(self.recheck_body(saved, requestId='5' * 32), gapResolved=True), 422),
            'bad draft id': (self.recheck_body(saved, draftId='x', requestId='6' * 32), 422),
            'request id reused with other reason': (self.recheck_body(saved, reason='different'), 409),
        }
        for name, (body, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.call('/api/v1/gap-draft-rechecks', body)[0], expected)
        self.assertEqual(len(self.rechecks(ctx, saved)[1]['rechecks']), 1)
        self.assertEqual(canonical_digest(self.project), before)
        for path in ('/api/v1/gap-drafts?' + urlencode(dict(snapshot=ctx['snapshotId'], case=CASE, expectation=EXPECTATION,
                                                          draft=saved['draftId'], rechecks='2')),
                     '/api/v1/gap-drafts?' + urlencode(dict(snapshot=ctx['snapshotId'], case=CASE, expectation=EXPECTATION,
                                                          rechecks='1'))):
            with self.subTest(path):
                self.assertEqual(self.call(path)[0], 400)

    def test_recheck_requires_confirmation_header(self):
        _, ctx = self.context()
        _, saved = self.call('/api/v1/gap-drafts', self.body(ctx))
        request = Request(self.base + '/api/v1/gap-draft-rechecks', data=json.dumps(self.recheck_body(saved)).encode(),
                          headers={'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                                   'Origin': self.base}, method='POST')
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=30)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()
        self.assertEqual(self.rechecks(ctx, saved)[1]['rechecks'], [])


if __name__ == '__main__':
    unittest.main()
