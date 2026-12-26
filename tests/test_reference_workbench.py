import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import reference_workbench as rw


class ReferenceWorkbenchTest(unittest.TestCase):
    def test_implicit_reset_candidates_remain_pending(self):
        docs = {'d': dict(revisionId='v', elements=[
            dict(kind='section', occurrenceId='a', sourceId='d', text='共通Reset仕様に従う'),
            dict(kind='section', occurrenceId='b', sourceId='d', text='Reset解除後の制約')])}
        index = rw.candidate_sections(docs)
        mention = rw.rr.extract_references(docs['d']['elements'][0])[0]
        result = rw.implicit_candidates(mention, 'd', 'a', index)
        self.assertEqual(result['resolutionState'], 'PENDING')
        self.assertEqual([c['occurrenceId'] for c in result['targetCandidates']], ['b'])

    def test_published_context_is_bound_to_scope_and_review(self):
        scope = dict(coverageScopeId='scope', snapshotId='s', profileId='p', generation=1,
                     documents=[dict(sourceId='doc', revisionId='v', sha256='hash')])
        target = dict(documentId='doc', revisionId='v', occurrenceId='b')
        edge = dict(referenceId='edge', sourceOccurrenceId='a', sourceDigest='ha', sourceRevisionId='v',
                    reviewState='APPROVED', semanticState='CONFIRMED', applicabilityState='TRUE',
                    relationKind='CONSTRAINS', resolutionState='RESOLVED', origin='EXPLICIT', targetCandidates=[target])
        publication = dict(scopeBinding=rw.scope_binding(scope), edges=[edge])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'references.sqlite3'
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE publications(scope TEXT,snapshot TEXT,profile TEXT,digest TEXT,body TEXT)')
            db.execute('INSERT INTO publications VALUES (?,?,?,?,?)',
                       ('scope', 's', 'p', rw.planner.digest(publication), rw.json.dumps(publication)))
            db.commit()
            db.close()
            metadata = {'a': dict(digest='ha', version='v', requires=[]),
                        'b': dict(digest='hb', version='v', documentId='doc', requires=[])}
            self.assertEqual(rw.apply_publication(path, scope, metadata), [])
            self.assertEqual(metadata['a']['requires'][0]['occurrenceId'], 'b')
            scope['generation'] = 2
            self.assertEqual(rw.apply_publication(path, scope, metadata)[0]['code'], 'REFERENCE_PUBLICATION_STALE')

    def test_reviewed_target_and_trace(self):
        mention = dict(referenceKind='REF-002', mention='表 2-3', origin='EXPLICIT')
        target = dict(documentId='d', revisionId='v', sourceId='d', occurrenceId='b', scope=None)
        edge = rw.rr.make_edge('edge', 'scope', 'a', mention,
            dict(targetCandidates=[target], resolutionState='AMBIGUOUS', availabilityState='AVAILABLE'))
        inventory = dict(edges=[edge], scans=[], missing=[], coverage=rw.rr.coverage([edge], source_scan_complete=False))
        shard = {'plan': {'snapshotId': 's', 'profileId': 'p', 'scopeId': 'scope'}}
        db = sqlite3.connect(':memory:', isolation_level=None)
        with patch('origin_workbench.current_scope', return_value=([], {})), patch('reference_workbench.inventory', return_value=inventory):
            call = lambda op, payload: rw.action('.', shard, db, op, 'reviewer', 'checked', payload)
            initial = call('reference-preview', {})
            params = dict(inventoryDigest=initial['previewDigest'], edgeId='edge', changes={
                'resolutionState': 'RESOLVED', 'targetCandidates': [target], 'reviewState': 'APPROVED'})
            preview = call('reference-review-preview', params)
            call('reference-review', dict(params, previewDigest=preview['previewDigest']))
            trace = call('reference-trace', dict(occurrenceId='a', maxDepth=4))
            self.assertEqual(trace['paths'][0]['path'], ['a', 'b'])

    def test_scope_inventory_includes_other_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute('CREATE TABLE revisions(document_id TEXT,revision_id TEXT,source_hash TEXT,manifest_digest TEXT)')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,document_id TEXT,revision_id TEXT,manifest_digest TEXT,kind TEXT,content_hash TEXT,text TEXT)')
            db.executemany('INSERT INTO revisions VALUES (?,?,?,?)', [('d1','v1','h1','m1'), ('d2','v2','h2','m2')])
            db.executemany('INSERT INTO occurrences VALUES (?,?,?,?,?,?,?)', [
                ('a','d1','v1','m1','PARAGRAPH','ha','表 2-3 を参照'),
                ('b','d2','v2','m2','TABLE','hb','表 2-3 Reset')])
            db.commit()
            db.close()
            scope = dict(documents=[dict(sourceId='d1',revisionId='v1',sha256='h1'),
                                    dict(sourceId='d2',revisionId='v2',sha256='h2')], entries=[])
            result = rw.inventory(tmp, {'plan': {'scopeId':'S'}, 'occurrenceRefs':{}}, scope)
            self.assertEqual(result['edges'][0]['targetCandidates'][0]['occurrenceId'], 'b')
            self.assertEqual(result['edges'][0]['resolutionState'], 'AMBIGUOUS')

    def test_inventory_retains_missing_and_unconfirmed_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT)')
            db.executemany('INSERT INTO occurrences VALUES (?,?,?)', [('a', 'ha', '表 2-3 を参照'),
                                                                      ('b', 'hb', '表 2-3 Reset')])
            db.commit()
            db.close()
            shard = {'plan': {'scopeId': 'scope'}, 'occurrenceRefs': {
                'a': dict(status='available', digest='ha', documentId='doc', version='1', elementType='PARAGRAPH'),
                'b': dict(status='available', digest='hb', documentId='doc', version='1', elementType='TABLE'),
                'c': dict(status='unavailable')}}
            result = rw.inventory(tmp, shard)
            self.assertEqual(result['missing'], ['c'])
            self.assertEqual(result['edges'][0]['resolutionState'], 'AMBIGUOUS')
            self.assertEqual(result['coverage']['denominatorState'], 'PROVISIONAL')
