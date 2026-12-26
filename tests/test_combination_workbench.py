import sqlite3
import tempfile
import unittest
from pathlib import Path

import combination_workbench as workbench


class CombinationWorkbenchTest(unittest.TestCase):
    def test_bound_approval_resume_and_undefined_outputs(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT,locator TEXT)')
            db.execute('INSERT INTO occurrences VALUES (?,?,?,?)', ('o', 'hash', 'Reset inhibits write', '{}'))
            db.commit()
            db.close()
            scope = dict(coverageScopeId='s', snapshotId='snap', profileId='p', generation=1,
                         documents=[dict(sourceId='d', revisionId='v', sha256='h')], entries=[dict(occurrenceId='o')])
            spec = dict(evidence=[dict(id='e', occurrenceId='o', start=0, quote='Reset inhibits write')],
                domains=[dict(id='reset', type='bool', evidenceRefs=['e']), dict(id='write', type='bool', evidenceRefs=['e'])],
                targets=['accept'], constraints=[], requirements=[dict(id='r', guard={'var': 'reset'},
                    effects=dict(accept=0), origin='EXPLICIT', evidenceRefs=['e'])])
            call = lambda op, actor, p: workbench.action(root, scope, op, actor, 'source review', p)
            token = call('combination-preview', 'author', spec)['previewDigest']
            digest = call('combination-save', 'author', dict(spec=spec, previewDigest=token))['specDigest']
            with self.assertRaises(ValueError):
                call('combination-approve-preview', 'author', dict(specDigest=digest))
            token = call('combination-approve-preview', 'reviewer', dict(specDigest=digest))['previewDigest']
            call('combination-approve', 'reviewer', dict(specDigest=digest, previewDigest=token))
            first = call('combination-generate', 'reviewer', dict(specDigest=digest, size=2))
            self.assertEqual(first['cursor'], '2')
            final = call('combination-generate', 'reviewer', dict(specDigest=digest, size=2))
            self.assertEqual(final['status'], 'COMPLETE_GENERATION')
            self.assertEqual(sum(r['rowState'] == 'UNDEFINED_CANDIDATE' for r in final['rows']), 2)
            scope['generation'] = 2
            with self.assertRaises(ValueError):
                call('combination-page', 'reviewer', dict(specDigest=digest))
