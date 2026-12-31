import tempfile
import unittest
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import review_comment_store as store
from reviews import Conflict


class CommentStoreTest(unittest.TestCase):
    def test_anchor_only_thread_and_duplicate_refs(self):
        model = SimpleNamespace(snapshot_id='S', profile='P', resolved={'A'},
                                records={'A': {'kind': 'Anchor', 'snapshot': {}}})
        with tempfile.TemporaryDirectory() as tmp, patch.object(store, 'cache_dir', return_value=Path(tmp)):
            request = dict(snapshotId='S', profileId='P', actorId='alice', operation='create',
                           anchorRefs=['A'], targetRefs=[], body='原文の指摘')
            thread = store.update(tmp, model, request)
            self.assertEqual(thread['anchorRefs'], ['A'])
            self.assertEqual(thread['targetRefs'], [])
            with self.assertRaises(ValueError):
                store.update(tmp, model, dict(request, anchorRefs=['A', 'A']))

    def test_filter_is_applied_before_result_limit(self):
        model = SimpleNamespace(profile='P', snapshot_id='S')
        with tempfile.TemporaryDirectory() as tmp, patch.object(store, 'cache_dir', return_value=Path(tmp)):
            db = store._connect(tmp)
            try:
                records = [dict(id='old', anchorRefs=['A'], targetRefs=['R'], baseSnapshotId='S', status='open')]
                records += [dict(id=str(i), anchorRefs=['B'], targetRefs=['X'], baseSnapshotId='S', status='open')
                            for i in range(1001)]
                db.executemany('INSERT INTO threads VALUES (?,?,?,?)',
                               [(r['id'], 'P', 1, json.dumps(r)) for r in records])
                for record in records:
                    store._project_thread(db, record, 'P')
                db.commit()
            finally:
                db.close()
            self.assertEqual([t['id'] for t in store.list_threads(tmp, model, anchor='A')], ['old'])
            page = store.thread_page(tmp, model, anchor='B', offset=1000, limit=10)
            self.assertEqual((len(page['threads']), page['total'], page['nextOffset']), (1, 1001, None))
            model.snapshot_id = 'S2'
            stale = store.thread_page(tmp, model, anchor='B', status='stale', limit=2)
            self.assertEqual((stale['total'], stale['nextOffset'], stale['counts']['stale']), (1001, 2, 1001))

    def test_reanchor_swap_is_simultaneous(self):
        model = SimpleNamespace(snapshot_id='S1', profile='P', resolved={'A', 'B'},
            records={'A': {'kind': 'Anchor', 'snapshot': {}}, 'B': {'kind': 'Anchor', 'snapshot': {}},
                     'R': {'kind': 'Requirement'}})
        with tempfile.TemporaryDirectory() as tmp, patch.object(store, 'cache_dir', return_value=Path(tmp)):
            base = dict(snapshotId='S1', profileId='P', actorId='alice')
            thread = store.update(tmp, model, dict(base, operation='create', anchorRefs=['A', 'B'],
                                                  targetRefs=['R'], body='note'))
            model.snapshot_id = 'S2'
            updated = store.update(tmp, model, dict(base, snapshotId='S2', operation='reanchor',
                threadId=thread['id'], expectedRevision=1, anchors={'A': 'B', 'B': 'A'}))
            self.assertEqual(updated['anchorRefs'], ['B', 'A'])
            self.assertEqual([h['event'] for h in updated['historyRefs']], ['create', 'reanchor', 'reanchor'])

    def test_preview_diff_is_plain_text_and_bounded(self):
        self.assertEqual(store.preview_diff('same', 'same')['diff'], '')
        result = store.preview_diff('old', '<script>new</script>')
        self.assertIn('-old\n+<script>new</script>', result['diff'])
        self.assertFalse(result['truncated'])
        self.assertTrue(store.preview_diff('x\n' * 2001, 'y')['truncated'])

    def test_anchor_binding_keeps_original_revision_until_explicit_reanchor(self):
        model = SimpleNamespace(snapshot_id='S1', profile='P', resolved={'A', 'B'},
            records={
                'A': {'kind': 'Anchor', 'artifact': 'F', 'snapshot': {'contentHash': 'old', 'span': {'startLine': 2}}},
                'B': {'kind': 'Anchor', 'artifact': 'F', 'snapshot': {'contentHash': 'new', 'span': {'startLine': 4}}},
                'R': {'kind': 'Requirement'}},
            anchor_spans={}, sources={'F': SimpleNamespace(hash='old')})
        with tempfile.TemporaryDirectory() as tmp, patch.object(store, 'cache_dir', return_value=Path(tmp)):
            base = dict(snapshotId='S1', profileId='P', actorId='alice')
            thread = store.update(tmp, model, dict(base, operation='create', anchorRefs=['A'], targetRefs=['R'], body='note'))
            model.snapshot_id = 'S2'; model.sources['F'].hash = 'new'
            model.records['A']['snapshot']['span']['startLine'] = 9
            binding = store.thread_anchor_binding(tmp, model, thread['id'], 'A')
            self.assertEqual((binding['snapshot']['contentHash'], binding['snapshot']['span']['startLine']), ('old', 2))
            with self.assertRaises(ValueError):
                store.thread_anchor_binding(tmp, model, thread['id'], 'B')
            updated = store.update(tmp, model, dict(base, snapshotId='S2', operation='reanchor',
                threadId=thread['id'], expectedRevision=1, anchors={'A': 'B'}))
            self.assertEqual(updated['anchorRefs'], ['B'])
            self.assertEqual(store.thread_anchor_binding(tmp, model, thread['id'], 'B')['snapshot']['contentHash'], 'new')

    def test_revision_snapshot_and_reanchor(self):
        model = SimpleNamespace(snapshot_id='S1', profile='P', resolved={'A', 'B'},
                                records={'A': {'kind': 'Anchor'}, 'B': {'kind': 'Anchor'}, 'R': {'kind': 'Requirement'}})
        with tempfile.TemporaryDirectory() as tmp, patch.object(store, 'cache_dir', return_value=Path(tmp)):
            base = dict(snapshotId='S1', profileId='P', actorId='alice')
            thread = store.update(tmp, model, dict(base, operation='create', anchorRefs=['A'], targetRefs=['R'], body='first'))
            args = dict(threadId=thread['id'], expectedRevision=1)
            updated = store.update(tmp, model, dict(base, **args, operation='resolve', reason='done'))
            self.assertEqual(updated['status'], 'resolved')
            self.assertNotIn('approval', updated)
            with self.assertRaises(Conflict):
                store.update(tmp, model, dict(base, **args, operation='reply', body='late'))
            model.snapshot_id = 'S2'; base['snapshotId'] = 'S2'; args['expectedRevision'] = 2
            self.assertEqual(store.list_threads(tmp, model, target='R')[0]['anchorRefs'], ['A'])
            with self.assertRaises(Conflict):
                store.update(tmp, model, dict(base, **args, operation='reopen'))
            changed = store.update(tmp, model, dict(base, **args, operation='reanchor', anchors={'A': 'B'}))
            self.assertEqual((changed['baseSnapshotId'], changed['anchorRefs']), ('S2', ['B']))
            self.assertEqual(changed['historyRefs'][-1]['event'], 'reanchor')
