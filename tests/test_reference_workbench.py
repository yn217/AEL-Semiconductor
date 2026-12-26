import sqlite3
import tempfile
import unittest
from pathlib import Path

import reference_workbench as rw


class ReferenceWorkbenchTest(unittest.TestCase):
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
