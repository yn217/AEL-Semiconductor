import sqlite3
import tempfile
import unittest
from pathlib import Path

import reference_workbench as rw


class ReferenceWorkbenchTest(unittest.TestCase):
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
