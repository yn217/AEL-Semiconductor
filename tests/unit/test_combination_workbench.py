import sqlite3
import tempfile
import unittest
from pathlib import Path

import combination_workbench as workbench


class CombinationWorkbenchTest(unittest.TestCase):
    def test_resource_subsets_preserve_unexplored_and_unknown(self):
        result = workbench.resource_set(dict(groups=[dict(resourceId='csr', variableIds=['sw', 'hw', 'reset'], maxOrder=2)]))
        self.assertEqual(len(result['rows']), 7)
        self.assertEqual(result['frontier'][0]['remaining'], '1')
        self.assertEqual(workbench.cc.evaluate({'var': 'other'}, result['rows'][0]), 'UNKNOWN')

    def test_bound_approval_resume_and_undefined_outputs(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT,locator TEXT,document_id TEXT,revision_id TEXT)')
            db.execute('INSERT INTO occurrences VALUES (?,?,?,?,?,?)', ('o', 'hash', 'Reset inhibits write', '{}', 'd', 'v'))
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
            before = call('combination-page', 'reviewer', dict(specDigest=digest, progressOnly=True))
            self.assertEqual(before['status'], 'NOT_STARTED')
            first = call('combination-generate', 'reviewer', dict(specDigest=digest, size=2))
            self.assertEqual(first['cursor'], '2')
            restored = call('combination-page', 'reviewer', dict(specDigest=digest, progressOnly=True))
            self.assertEqual(restored['cursor'], first['cursor'])
            with self.assertRaisesRegex(ValueError, 'cursor changed'):
                call('combination-generate', 'reviewer', dict(specDigest=digest, size=2, expectedCursor='0'))
            final = call('combination-generate', 'reviewer', dict(specDigest=digest, size=2))
            self.assertEqual(final['status'], 'COMPLETE_GENERATION')
            self.assertEqual(sum(r['rowState'] == 'UNDEFINED_CANDIDATE' for r in final['rows']), 2)
            filtered = call('combination-page', 'reviewer', dict(specDigest=digest, state='DEFINED', limit=1))
            self.assertEqual(filtered['filteredTotal'], '2')
            self.assertEqual(filtered['evidence']['e']['artifactId'], 'd')
            wide = dict(spec, domains=[dict(id='count', type='int', width=64, signed=False,
                thresholds=['9223372036854775807'], thresholdEvidenceRefs=['e'], evidenceRefs=['e'])],
                requirements=[dict(id='wide', guard={'eq': ['count', '9223372036854775807']},
                    effects=dict(accept=1), origin='EXPLICIT', evidenceRefs=['e'])])
            token = call('combination-preview', 'author', wide)['previewDigest']
            wd = call('combination-save', 'author', dict(spec=wide, previewDigest=token))['specDigest']
            token = call('combination-approve-preview', 'reviewer', dict(specDigest=wd))['previewDigest']
            call('combination-approve', 'reviewer', dict(specDigest=wd, previewDigest=token))
            result = call('combination-generate', 'reviewer', dict(specDigest=wd))
            exact = next(r for r in result['rows'] if r['assignments']['count'] == '9223372036854775807')
            self.assertEqual(exact['outputs'][0]['definitionState'], 'DEFINED')
            with self.assertRaises(ValueError):
                call('combination-preview', 'author', dict(wide, domains=[dict(wide['domains'][0],
                    thresholds=[9223372036854775807])]))
            gw = workbench.graph_workbench
            unknown = {k: 'unspecified' for k in gw.graph.UNKNOWN_FIELDS}
            nodes = [dict(id=i, name=i, kind=k, scopeId='s', unknownReasons=unknown)
                     for i, k in [('A', 'Event'), ('B', 'Event'), ('R', 'Resource')]]
            edges = [dict(edgeId=i, fromNodeId=i, toNodeId='R', kind='UPDATES', origin='EXPLICIT',
                          evidenceRefs=['e'], sourceOccurrenceRefs=['o']) for i in ('A', 'B')]
            graph = dict(nodes=nodes, edges=edges, evidence=spec['evidence'])
            gcall = lambda op, p: gw.action(root, scope, op, 'reviewer', 'source review', p)
            token = gcall('graph-preview', graph)['previewDigest']
            saved = gcall('graph-save', dict(graph=graph, previewDigest=token))
            for edge in ('A', 'B'):
                review = dict(expectedDigest=saved['digest'], edgeId=edge, decision='CONFIRMED')
                token = gcall('graph-review-preview', review)['previewDigest']
                saved = gcall('graph-review', dict(review, previewDigest=token))
            groups = call('combination-graph-groups', 'author', {})
            self.assertEqual(groups['groups'][0]['events'], ['A', 'B'])
            resource_spec = dict(spec, domains=[dict(id=i, type='bool', evidenceRefs=['e']) for i in ('A', 'B')],
                requirements=[dict(id='r', guard={'var': 'A'}, effects=dict(accept=0), resource='R',
                                   origin='EXPLICIT', evidenceRefs=['e'])],
                generationPolicy=dict(mode='RESOURCE_CONFLICT', graphDigest=groups['graphDigest'],
                    groups=[dict(resourceId='R', variableIds=['A', 'B'], maxOrder=1, evidenceRefs=['e'])]))
            token = call('combination-preview', 'author', resource_spec)['previewDigest']
            resource_digest = call('combination-save', 'author', dict(spec=resource_spec, previewDigest=token))['specDigest']
            token = call('combination-approve-preview', 'reviewer', dict(specDigest=resource_digest))['previewDigest']
            call('combination-approve', 'reviewer', dict(specDigest=resource_digest, previewDigest=token))
            result = call('combination-generate', 'reviewer', dict(specDigest=resource_digest))
            self.assertEqual(result['status'], 'FRONTIER_REMAINS')
            self.assertEqual(result['frontier'][0]['remaining'], '1')
            symbolic = dict(spec, generationPolicy=dict(mode='SYMBOLIC'))
            token = call('combination-preview', 'author', symbolic)['previewDigest']
            sd = call('combination-save', 'author', dict(spec=symbolic, previewDigest=token))['specDigest']
            token = call('combination-approve-preview', 'reviewer', dict(specDigest=sd))['previewDigest']
            call('combination-approve', 'reviewer', dict(specDigest=sd, previewDigest=token))
            regions = call('combination-generate', 'reviewer', dict(specDigest=sd))
            self.assertEqual(len(regions['rows']), 2)
            self.assertEqual(sum(int(r['region']['representedRows']) for r in regions['rows']), 4)
            limited = dict(spec, requirements=[dict(spec['requirements'][0],
                guard={'and': [{'var': 'reset'}, {'var': 'write'}]})],
                generationPolicy=dict(mode='SYMBOLIC', maxStates=1, maxRegions=1))
            token = call('combination-preview', 'author', limited)['previewDigest']
            ld = call('combination-save', 'author', dict(spec=limited, previewDigest=token))['specDigest']
            token = call('combination-approve-preview', 'reviewer', dict(specDigest=ld))['previewDigest']
            call('combination-approve', 'reviewer', dict(specDigest=ld, previewDigest=token))
            result = call('combination-generate', 'reviewer', dict(specDigest=ld))
            for _ in range(10):
                if not result['frontierCount']:
                    break
                page = call('combination-frontier-page', 'reviewer', dict(specDigest=ld))
                result = call('combination-frontier-resume', 'reviewer', dict(specDigest=ld,
                    frontierIndex=0, frontierDigest=page['frontierDigest']))
                with self.assertRaises(ValueError):
                    call('combination-frontier-resume', 'reviewer', dict(specDigest=ld,
                        frontierIndex=0, frontierDigest=page['frontierDigest']))
            self.assertEqual(result['frontierCount'], 0)
            result = call('combination-generate', 'reviewer', dict(specDigest=ld))
            while result['status'] == 'RUNNING':
                result = call('combination-generate', 'reviewer', dict(specDigest=ld))
            self.assertEqual(result['status'], 'COMPLETE_GENERATION')
            self.assertEqual(sum(int(r['region']['representedRows']) for r in result['rows']), 4)
            scope['generation'] = 2
            with self.assertRaises(ValueError):
                call('combination-page', 'reviewer', dict(specDigest=digest))
