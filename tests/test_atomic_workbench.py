import sqlite3
import tempfile
import unittest
from pathlib import Path

from atomic_workbench import prepare, revise_bound, decide_bound, workbench_page
from requirement_atom_store import Store
from source_coverage_store import SourceCoverageStore
from source_identity import SourceLedger, element, manifest_digest


class AtomicWorkbenchTest(unittest.TestCase):
    def test_bound_revision_and_review_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            identity = SourceLedger(root / 'identity.db')
            elements = [element('E', 'PARAGRAPH', 'Write updates pointer.', {'line': 1})]
            rev = ('R', manifest_digest(elements))
            preview = identity.preview('D', rev, elements, 'hash')
            identity.commit(preview, elements, 'hash')
            occ = identity.db.execute('SELECT occurrence_id FROM occurrences').fetchone()[0]
            scope = dict(coverageScopeId='C', projectId='P', snapshotId='S', profileId='p',
                         inventoryDigest='i', decompositionDigest='d', policyVersion='v',
                         denominatorState='PROVISIONAL', documents=[dict(sourceId='D', registration='REGISTERED')],
                         units=[dict(unitRef='U', sourceId='D', kind='markdown-range', decomposition='COMPLETE', elementCount=1)],
                         entries=[dict(entryId='E', occurrenceId=occ, sourceId='D', unitRef='U',
                                       processingRole='PRIMARY', processingState='PENDING')])
            coverage = SourceCoverageStore(directory / 'source.sqlite3')
            coverage.save_scope(scope, 'reviewer', 'initial')
            scope = coverage.load_scope('C')
            spec = dict(groupId='G', scope=dict(ip='FIFO'), sources=[
                dict(occurrenceId=occ, locatorRef='L', text='Write updates pointer.', start=0)],
                children=[dict(draftId='A', occurrenceId=occ, locatorRef='L', quote='Write updates pointer.',
                               trigger=dict(event='write'), effect=dict(kind='update', target='pointer', value=1))])
            result, digest = prepare(spec, scope, identity.db)
            store = Store(directory / 'atoms.sqlite3')
            rid = store.record_run(result, 'S', 'pv', 'v', digest, 'author')
            store.db.close()
            decide_bound(root, 'S', 'p', rid, 'A', 'APPROVED', 'reviewer', 'checked')
            changes = dict(children=[dict(spec['children'][0], effect=dict(kind='update', target='pointer', value=2))])
            preview = revise_bound(root, 'S', 'p', rid, changes, 'reviewer')
            new = revise_bound(root, 'S', 'p', rid, changes, 'reviewer', preview['previewDigest'])['runId']
            old = workbench_page(root, 'S', 'p', rid)['review']
            self.assertTrue(old['stale'])
            self.assertEqual(old['drafts'][0]['currentReview']['decidedBefore'], 'APPROVED')
            with self.assertRaises(ValueError):
                decide_bound(root, 'S', 'p', rid, 'A', 'APPROVED', 'reviewer', 'again')
            self.assertTrue(workbench_page(root, 'S', 'p', new)['review']['current'])
            coverage.close()
            identity.close()
