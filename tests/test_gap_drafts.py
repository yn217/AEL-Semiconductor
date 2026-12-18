from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gap_drafts


class GapDraftTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.model = SimpleNamespace(root=Path(self.temp.name).resolve(), snapshot_id='S', profile='default')
        self.ctx = dict(snapshotId='S', profileId='default', previewDigest='D',
                        anchors={'A': dict(text='original', textDigest='hash')})
        self.patch = patch.object(gap_drafts, 'context', return_value=self.ctx)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.body = dict(expectedSnapshotId='S', profileId='default', previewDigest='D', caseId='C',
                         expectationId='E', anchorId='A', draftId=None, expectedRevision=0,
                         requestId='a'*32, replacement='new text', reason='reason')

    def test_revision_replay_and_conflict(self):
        first = gap_drafts.save(self.model, self.body)
        self.assertEqual(gap_drafts.save(self.model, self.body), first)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(self.body, reason='different'))
        update = dict(self.body, draftId=first['draftId'], expectedRevision=1, requestId='b'*32)
        second = gap_drafts.save(self.model, update)
        self.assertEqual(second['revision'], 2)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(update, requestId='c'*32))
        drafts, count = gap_drafts.list_drafts(self.model, 'C', 'E')
        self.assertEqual((count, drafts[0]['revision']), (1, 2))
        self.assertEqual(list(self.model.root.glob('*.md')), [])

    def test_stale_or_unresolved_never_creates_workspace(self):
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(self.body, expectedSnapshotId='old'))
        with self.assertRaises(ValueError):
            gap_drafts.save(self.model, dict(self.body, anchorId='missing'))
        self.assertFalse((self.model.root / '.sael-workbench').exists())

    def test_concurrent_revision_has_one_winner(self):
        first = gap_drafts.save(self.model, self.body)
        def update(token):
            try:
                return gap_drafts.save(self.model, dict(self.body, draftId=first['draftId'],
                    expectedRevision=1, requestId=token))['revision']
            except gap_drafts.DraftConflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(update, ['b'*32, 'c'*32]), [2, 'conflict'])

    def test_rebase_requires_explicit_confirmation_and_keeps_history(self):
        first = gap_drafts.save(self.model, self.body)
        self.ctx.update(snapshotId='S2', previewDigest='D2')
        update = dict(self.body, expectedSnapshotId='S2', previewDigest='D2', draftId=first['draftId'],
                      expectedRevision=1, requestId='b'*32)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, update)
        second = gap_drafts.save(self.model, dict(update, rebase=True))
        self.assertEqual((second['revision'], second['rebasedFromRevision']), (2, 1))
        from contextlib import closing
        with closing(gap_drafts._connect_read(gap_drafts._path(self.model.root))) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM draft_revision').fetchone()[0], 2)

    def test_history_and_draft_pagination_are_scoped(self):
        first = gap_drafts.save(self.model, self.body)
        for revision in range(1, 22):
            gap_drafts.save(self.model, dict(self.body, draftId=first['draftId'],
                expectedRevision=revision, requestId=f'{revision:032x}'))
        for index in range(1, 22):
            gap_drafts.save(self.model, dict(self.body, requestId=f'{index+100:032x}'))
        page, cursor = gap_drafts.draft_history(self.model, 'C', 'E', first['draftId'])
        self.assertEqual([r['revision'] for r in page], list(range(22, 2, -1)))
        tail, end = gap_drafts.draft_history(self.model, 'C', 'E', first['draftId'], cursor)
        self.assertEqual([r['revision'] for r in tail], [2, 1])
        self.assertIsNone(end)
        self.assertEqual(gap_drafts.draft_history(self.model, 'OTHER', 'E', first['draftId']), ([], None))
        a, count = gap_drafts.list_drafts(self.model, 'C', 'E')
        b, _ = gap_drafts.list_drafts(self.model, 'C', 'E', 20)
        self.assertEqual((len(a), len(b), count), (20, 2, 22))
        self.assertEqual(len({r['draftId'] for r in a+b}), 22)


    def test_request_and_revision_match_openapi_contract(self):
        import json
        from jsonschema import Draft202012Validator
        api = json.loads((Path(__file__).resolve().parents[1] / 'api/openapi.json').read_text(encoding='utf8'))
        operation = api['paths']['/api/v1/gap-drafts']
        def validator(schema):
            return Draft202012Validator(dict(schema, components=api['components']))
        request = validator(operation['post']['requestBody']['content']['application/json']['schema'])
        revision = validator({'$ref': '#/components/schemas/GapDraftRevision'})
        history = validator(operation['get']['responses']['200']['content']['application/json']['schema'])
        self.ctx['anchors']['A'].update(artifact='ART-SPEC', artifactHash='h',
            span=dict(startLine=1, startColumn=1, endLine=1, endColumn=9))
        self.assertTrue(request.is_valid(self.body))
        first = gap_drafts.save(self.model, self.body)
        self.assertTrue(revision.is_valid(first), list(revision.iter_errors(first)))
        update = dict(self.body, draftId=first['draftId'], expectedRevision=1, requestId='b'*32, rebase=False)
        self.assertTrue(request.is_valid(update))
        second = gap_drafts.save(self.model, update)
        page, cursor = gap_drafts.draft_history(self.model, 'C', 'E', first['draftId'])
        self.assertTrue(history.is_valid(dict(history=page, nextBefore=cursor)))
        self.assertEqual([r['revision'] for r in page], [second['revision'], first['revision']])
        # The contract rejects what save() rejects.
        for bad in (dict(self.body, extra=1), {k: v for k, v in self.body.items() if k != 'reason'},
                    dict(self.body, requestId='A'*32), dict(self.body, draftId='GDR-1'),
                    dict(self.body, reason=''), dict(self.body, expectedRevision=-1)):
            with self.subTest(bad=sorted(set(bad) ^ set(self.body)) or bad):
                self.assertFalse(request.is_valid(bad))
                with self.assertRaises(ValueError):
                    gap_drafts.save(self.model, dict(bad, requestId=bad.get('requestId', 'c'*32)))
        self.assertFalse(revision.is_valid(dict(first, status='approved')))


if __name__ == '__main__':
    unittest.main()
