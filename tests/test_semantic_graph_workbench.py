import sqlite3
import tempfile
import unittest
from pathlib import Path

import semantic_graph_workbench as workbench


class SemanticGraphWorkbenchTest(unittest.TestCase):
    def test_atomic_candidates_preserve_hierarchy_and_guards(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE occurrences(occurrence_id TEXT,text TEXT)')
        db.execute('INSERT INTO occurrences VALUES (?,?)', ('o', 'Write updates pointer'))
        scope = dict(coverageScopeId='s', entries=[dict(occurrenceId='o')])
        base = dict(trigger=dict(event='write'), effect=dict(kind='update', target='pointer'),
                    guard=dict(op='and', args=[dict(symbol='a'), dict(symbol='b')]), classification='EXPLICIT',
                    sourceEvidence=[dict(occurrenceId='o', quote='Write updates pointer')])
        drafts = [dict(base, draftId=str(i), scope=dict(instancePath=['top', i])) for i in ('u0', 'u1')]
        spec, unresolved = workbench.from_drafts(drafts, scope, db)
        self.assertFalse(unresolved)
        self.assertEqual(len(spec['nodes']), 4)
        self.assertEqual(spec['edges'][0]['condition']['op'], 'AND')
        self.assertTrue(all(e['reviewState'] == 'PROPOSED' for e in spec['edges']))

    def test_source_bound_review_and_exploration(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / '.sael' / 'coverage'
            directory.mkdir(parents=True)
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute('CREATE TABLE occurrences(occurrence_id TEXT,content_hash TEXT,text TEXT,locator TEXT)')
            db.execute('INSERT INTO occurrences VALUES (?,?,?,?)', ('o', 'hash', 'Write updates occupancy', '{}'))
            db.commit()
            db.close()
            scope = dict(coverageScopeId='s', snapshotId='snap', profileId='p', generation=1,
                         documents=[dict(sourceId='d', revisionId='v', sha256='h')],
                         entries=[dict(occurrenceId='o', processingRole='PRIMARY')])
            unknown = {k: 'unspecified' for k in workbench.graph.UNKNOWN_FIELDS}
            nodes = [dict(id=i, kind=k, name=i, scopeId='s', unknownReasons=unknown)
                     for i, k in [('write', 'Event'), ('read', 'Event'), ('occ', 'Resource')]]
            edges = [dict(edgeId=i, fromNodeId=i, toNodeId='occ', kind='UPDATES', origin='EXPLICIT',
                          evidenceRefs=['e'], sourceOccurrenceRefs=['o']) for i in ('write', 'read')]
            spec = dict(nodes=nodes, edges=edges, evidence=[dict(id='e', occurrenceId='o', start=0, quote='Write updates occupancy')])
            call = lambda op, payload: workbench.action(root, scope, op, 'reviewer', 'source checked', payload)
            preview = call('graph-preview', spec)
            saved = call('graph-save', dict(graph=spec, previewDigest=preview['previewDigest']))
            review = dict(expectedDigest=saved['digest'], edgeId='write', decision='CONFIRMED')
            token = call('graph-review-preview', review)['previewDigest']
            call('graph-review', dict(review, previewDigest=token))
            page = call('graph-page', dict(nodeId='occ'))
            self.assertEqual(page['total'], 2)
            self.assertEqual(page['edges'][0]['reviewState'], 'CONFIRMED')
            old = call('graph-page', dict(version=1, nodeId='occ'))
            self.assertEqual(old['edges'][0]['reviewState'], 'PROPOSED')
            self.assertEqual(old['latestVersion'], 2)
            self.assertEqual(call('graph-history', {})['total'], 2)
            scan = dict(expectedDigest=page['digest'], occurrenceId='o', state='REVIEWED')
            token = call('graph-scan-preview', scan)['previewDigest']
            call('graph-scan-review', dict(scan, previewDigest=token))
            self.assertEqual(call('graph-explore', {})['summary']['unparsedSourceCount'], 0)
            result = call('graph-explore', {})['result']
            self.assertTrue(any(f['patternId'] == 'PAT-001' for f in result['findings']))
            first = call('graph-explore', dict(policy=dict(maxFindings=1)))
            self.assertTrue(first['summary']['cursor'])
            resumed = call('graph-explore-resume', dict(runId=first['summary']['runId']))
            self.assertEqual(resumed['summary']['parentRunId'], first['summary']['runId'])
            saved_page = call('graph-exploration-page', dict(runId=resumed['summary']['runId']))
            self.assertEqual(saved_page['summary']['runId'], resumed['summary']['runId'])
            self.assertNotEqual(first['result']['findings'], resumed['result']['findings'])
            import finding_workbench as findings
            graph_db = sqlite3.connect(directory / 'semantic-graph.sqlite3')
            binding = workbench.references.scope_binding(scope)
            self.assertEqual(findings.graph_run_summary(graph_db, binding, resumed['summary']['runId'])['parentRunId'],
                             first['summary']['runId'])
            with self.assertRaises(ValueError):
                findings.graph_run_summary(graph_db, 'wrong-binding', resumed['summary']['runId'])
            graph_db.close()
            manifest = findings.search_manifest(root, binding, scope, first['summary']['runId'])
            self.assertTrue(manifest['truncated'])
            scan = dict(expectedDigest=call('graph-page', {})['digest'], occurrenceId='o', state='PARTIAL')
            token = call('graph-scan-preview', scan)['previewDigest']
            call('graph-scan-review', dict(scan, previewDigest=token))
            with self.assertRaises(ValueError):
                findings.search_manifest(root, binding, scope, first['summary']['runId'])
            frontier = call('graph-explore', dict(policy=dict(maxSteps=1)))
            self.assertTrue(frontier['summary']['truncated'])
            page = call('graph-exploration-page', dict(policy=dict(maxSteps=1), kind='frontier', limit=1))
            self.assertEqual(len(page['result']['frontier']), 1)
            old_binding = workbench.references.scope_binding(scope)
            scope['generation'] = 2
            db = sqlite3.connect(directory / 'identity.sqlite3')
            db.execute("UPDATE occurrences SET content_hash='new',text='Changed source'")
            db.commit()
            db.close()
            self.assertTrue(any(b['binding'] == old_binding for b in call('graph-bindings', {})['bindings']))
            preview = call('graph-rebase-preview', dict(sourceBinding=old_binding))
            self.assertEqual(preview['staleEdges'], 2)
            call('graph-rebase', dict(sourceBinding=old_binding, previewDigest=preview['previewDigest']))
            page = call('graph-page', {})
            self.assertTrue(all(e['reviewState'] == 'STALE' for e in page['edges']))
            with self.assertRaises(ValueError):
                call('graph-review-preview', dict(expectedDigest=page['digest'], edgeId='write', decision='CONFIRMED'))
