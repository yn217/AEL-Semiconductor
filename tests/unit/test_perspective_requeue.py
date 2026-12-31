from pathlib import Path
import sqlite3
import tempfile
import unittest

import extraction_perspectives as model
from perspective_workbench import import_results, page, pending_requeues, request_requeue, request_requeues, SCHEMA
from planner_workbench import completed_results
from source_coverage_store import SourceCoverageStore


class RequeueTest(unittest.TestCase):
    def test_request_is_durable_and_planner_reopens_until_new_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / '.sael/coverage'
            folder.mkdir(parents=True)
            scope = dict(coverageScopeId='S', projectId='P', snapshotId='SN', profileId='p',
                         inventoryDigest='i', decompositionDigest='d', policyVersion='v',
                         denominatorState='PROVISIONAL', documents=[dict(sourceId='D', registration='REGISTERED')],
                         units=[dict(unitRef='U', sourceId='D', kind='markdown-range',
                                     decomposition='COMPLETE', elementCount=1)],
                         entries=[dict(entryId='O', occurrenceId='O', sourceId='D', unitRef='U',
                                       processingRole='PRIMARY', processingState='PENDING',
                                       disposition='UNKNOWN', reviewState='PENDING')])
            store = SourceCoverageStore(folder / 'source.sqlite3')
            try:
                store.save_scope(scope, 'test', 'fixture')
                scope = store.load_scope('S')
            finally:
                store.close()
            path = folder / 'perspectives.sqlite3'
            db = sqlite3.connect(path)
            db.executescript(SCHEMA)
            library = model.common_library()
            result = dict(scopeId='S', occurrenceId='O', perspectiveId='PER-001', perspectiveRevision=1,
                          inputDigest='hash', processingState='COMPLETE', disposition='EXTRACTED',
                          requirementRefs=['R'], reviewState='PENDING',
                          sourceEvidence=[dict(quote='read', locatorRef='L')])
            binding = dict(O=dict(hash='hash', text='read'))
            import_results(db, scope, library, [result], binding)
            generation = scope['generation']
            with self.assertRaises(ValueError):
                request_requeue(root, 'SN', 'p', 'S', generation+1, 'O', 'PER-001', 'a', 'retry')
            with self.assertRaises(ValueError):
                request_requeues(root, 'SN', 'p', 'S', generation,
                                 [('O', 'PER-001'), ('O', 'MISSING')], 'a', 'retry')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM requeue_requests').fetchone()[0], 0)
            batch = request_requeues(root, 'SN', 'p', 'S', generation,
                                     [('O', 'PER-001'), ('O', 'PER-001')], 'a', 'retry')
            self.assertEqual([r['status'] for r in batch], ['QUEUED', 'ALREADY_QUEUED'])
            queued = batch[0]
            self.assertEqual(queued['status'], 'QUEUED')
            self.assertEqual(request_requeue(root, 'SN', 'p', 'S', generation, 'O', 'PER-001', 'a', 'retry')['status'],
                             'ALREADY_QUEUED')
            self.assertTrue(page(db, scope, perspective='PER-001')['items'][0]['queued'])
            metadata = dict(O=dict(digest='hash'))
            self.assertNotIn(('O', 'PER-001', 1), completed_results(scope, metadata, library, {}, None, path))
            import_results(db, scope, library, [dict(result, attempt=2)], binding)
            self.assertFalse(pending_requeues(db, scope, model.library_digest(library)))
            self.assertIn(('O', 'PER-001', 1), completed_results(scope, metadata, library, {}, None, path))
            db.close()
