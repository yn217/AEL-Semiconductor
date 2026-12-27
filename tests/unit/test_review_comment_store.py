import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import review_comment_store as store
from reviews import Conflict


class CommentStoreTest(unittest.TestCase):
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
