"""REM-026: registered gap kinds remain distinct, including incomplete search scope."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.combination.formal_gap_read import (registered_gaps, registered_gap_reviews, registered_gap_detail,
                                              registered_gap_page_basis)


class FormalGapReadTest(unittest.TestCase):
    def test_conflict_rules_do_not_substitute_missing_or_other_profile_cases(self):
        target = dict(kind='interaction_expectation', caseRef='C', expectationId='E')
        record = dict(id='G', gapKind='conflict', profileId='p', lifecycle='draft', reason='conflict',
                      sourceAnchorRefs=[], searchScope=dict(inspectedUnitRefs=['U'], missingUnitRefs=[]),
                      targets=[target])
        case = dict(kind='InteractionCase', profileId='p', lifecycle='draft',
                    expectations=[dict(id='E', expectation=dict(kind='literal', value=1, sourceAnchorRefs=[]))])
        model = SimpleNamespace(profile='p', snapshot_id='S', by_kind={'GapRecord': [record]},
                                resolved={'C'}, records={'C': case}, anchor_spans={})
        rule = registered_gaps(model)[0]['conflictRules'][0]
        self.assertTrue(rule['available'])
        self.assertEqual(rule['expectation']['expectation']['value'], 1)
        case['profileId'] = 'other'
        self.assertFalse(registered_gaps(model)[0]['conflictRules'][0]['available'])

    def test_registered_action_index_filters_head_and_evidence_actions(self):
        from test_gap_record import ACTION, GAP, model
        from sael.combination.formal_gap_read import registered_gap_actions
        m = model()
        valid = dict(ACTION)
        next_action = dict(ACTION, id='GACT-2', previousActionId=valid['id'])
        recheck = dict(ACTION, id='GACT-3', action='recheck')
        m.records.update({GAP['id']: GAP, valid['id']: valid, next_action['id']: next_action,
                          recheck['id']: recheck})
        m.by_kind = {'GapAction': [valid, next_action, recheck]}
        self.assertEqual([a['id'] for a in registered_gap_actions(m, GAP['id'], None)], [valid['id']])
        self.assertEqual([a['id'] for a in registered_gap_actions(m, GAP['id'], valid['id'])], [next_action['id']])

    def test_cached_projection_keeps_live_fields_separate(self):
        model = SimpleNamespace(profile='p', snapshot_id='S', by_kind={'GapRecord': [
            dict(id='G', gapKind='conflict', profileId='p', lifecycle='draft', reason='reason',
                 sourceAnchorRefs=[], searchScope=dict(inspectedUnitRefs=[], missingUnitRefs=[]), targets=[])]},
            resolved=set(), records={}, anchor_spans={})
        page = registered_gap_page_basis(model)
        page[0]['reviewState'] = 'confirmed'
        self.assertNotIn('reviewState', registered_gap_page_basis(model)[0])
        self.assertIsNotNone(model._registered_gap_projection)

    def test_registered_detail_reads_canonical_history(self):
        from tempfile import TemporaryDirectory
        from sael.combination.gap_journal import GapJournal
        from gap_review import GapState
        from sael.source.model_loader import digest

        with TemporaryDirectory() as directory:
            root = Path(directory)
            record = dict(id='GAP-FORMAL', kind='GapRecord', revision=1, profileId='p', lifecycle='draft')
            model = SimpleNamespace(root=root, profile='p', snapshot_id='S', records={record['id']: record})
            empty = registered_gap_detail(model, record['id'])
            self.assertEqual(empty['history'], [])
            self.assertFalse((root / '.sael-workbench').exists())
            path = root / '.sael-workbench' / 'canonical-gap-actions.sqlite'
            path.parent.mkdir()
            journal = GapJournal(path)
            journal.initialize(GapState(record['id'], 1, digest(record), 'p', ('target',), ('unit',)))
            action = dict(id='GA-A', gapRef=record['id'], gapRevision=1, gapDigest=digest(record),
                          profileId='p', previousActionId=None, action='confirm', reason='checked',
                          actorId='reviewer', relatedRefs=[])
            journal.submit(action, verify_review=lambda *a, **k: True, references={},
                           snapshot_id='S', rechecks={}, basis=dict(approvable=True))
            result = registered_gap_detail(model, record['id'])
            self.assertEqual(result['state']['review'], 'confirmed')
            self.assertEqual(result['history'][0]['actorId'], 'reviewer')
            self.assertTrue(result['history'][0]['applied'])
            model.profile = 'other'
            with self.assertRaises(KeyError):
                registered_gap_detail(model, record['id'])

    def test_canonical_heads_are_version_bound_and_read_only(self):
        import json
        import sqlite3
        from contextlib import closing
        from tempfile import TemporaryDirectory
        from sael.source.model_loader import digest

        with TemporaryDirectory() as directory:
            root = Path(directory)
            record = dict(id='GAP-A', revision=2)
            model = SimpleNamespace(root=root, profile='p', snapshot_id='S2',
                                    records={'GAP-A': record})
            gaps = [dict(id='GAP-A')]
            self.assertEqual(registered_gap_reviews(model, gaps), {})
            path = root / '.sael-workbench' / 'canonical-gap-actions.sqlite'
            self.assertFalse(path.exists())
            path.parent.mkdir()
            state = dict(revision=2, digest=digest(record), profile='p', review='confirmed',
                         disposition='resolved', head='GA-A', recheck_snapshot='S1')
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE gap_state (gap_id TEXT PRIMARY KEY, state TEXT NOT NULL)')
                db.execute('INSERT INTO gap_state VALUES (?,?)', ('GAP-A', json.dumps(state)))
            self.assertEqual(registered_gap_reviews(model, gaps)['GAP-A']['review'], 'stale')
            model.snapshot_id = 'S1'
            self.assertEqual(registered_gap_reviews(model, gaps)['GAP-A']['disposition'], 'resolved')
            record['revision'] = 3
            self.assertEqual(registered_gap_reviews(model, gaps)['GAP-A']['review'], 'stale')

    def test_requested_heads_across_sqlite_batches(self):
        import json
        import sqlite3
        from contextlib import closing
        from tempfile import TemporaryDirectory
        from sael.source.model_loader import digest
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / '.sael-workbench' / 'canonical-gap-actions.sqlite'
            path.parent.mkdir()
            records = {f'GAP-{i}': dict(id=f'GAP-{i}', revision=1) for i in range(1100)}
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE gap_state (gap_id TEXT PRIMARY KEY, state TEXT NOT NULL)')
                db.executemany('INSERT INTO gap_state VALUES (?,?)',
                    [(key, json.dumps(dict(revision=1, digest=digest(record), profile='p',
                        review='confirmed', disposition='open', head='A'))) for key, record in records.items()])
            model = SimpleNamespace(root=root, profile='p', snapshot_id='S', records=records)
            result = registered_gap_reviews(model, list(records.values())[:1001])
            self.assertEqual(len(result), 1001)
            self.assertNotIn('GAP-1001', result)

    def test_http_filters_registered_records_without_promoting_candidates(self):
        import json
        import shutil
        from http.server import ThreadingHTTPServer
        from tempfile import TemporaryDirectory
        from threading import Thread
        from urllib.parse import urlencode
        from urllib.request import Request, urlopen
        import model_loader
        import serve

        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory() as directory:
            project = Path(directory) / 'fifo'
            shutil.copytree(root / 'examples/sync_fifo', project)
            model = model_loader.load(project)
            for kind in ('spec_missing', 'evidence_unconfirmed', 'conflict'):
                model.by_kind['GapRecord'].append(dict(id='GAP-' + kind.upper(), gapKind=kind,
                    profileId=model.profile, lifecycle='draft', reason='fixture',
                    sourceAnchorRefs=[], searchScope=dict(inspectedUnitRefs=['U'], missingUnitRefs=[]),
                    targets=[dict(kind='decision_cell', tableRef='DT', selections={}, outputId='OUT')]))
            state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
                task_providers=(), task_adapters={}, external_send_enabled=False))
            state.publish(model)
            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass
            with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.project, server.state = project, state
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    for group, kind in [('spec_missing', 'spec_missing'),
                                        ('basis_unconfirmed', 'evidence_unconfirmed'), ('conflict', 'conflict')]:
                        query = urlencode(dict(snapshot=model.snapshot_id, start=0, size=100, group=group))
                        request = Request('http://127.0.0.1:%s/api/v1/gaps?%s' % (server.server_port, query),
                                          headers={'X-SAEL-Session': state.token})
                        with urlopen(request, timeout=30) as response:
                            data = json.load(response)
                        formal = [g for g in data['gaps'] if g.get('formal')]
                        self.assertEqual([g['gapKind'] for g in formal], [kind])
                        self.assertEqual(formal[0]['lifecycle'], 'draft')
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_distinct_kinds_and_incomplete_scope(self):
        def record(ident, kind, missing=()):
            return dict(id=ident, gapKind=kind, profileId='p', lifecycle='draft', reason='review',
                sourceAnchorRefs=['A'], searchScope=dict(inspectedUnitRefs=['U'], missingUnitRefs=list(missing)),
                targets=[dict(kind='decision_cell', tableRef='DT', selections={}, outputId='OUT')])
        rows = [record('G1', 'spec_missing'), record('G2', 'evidence_unconfirmed'),
                record('G3', 'conflict'), record('G4', 'spec_missing', ['UNFETCHED']),
                record('G5', 'missing_plan')]
        model = SimpleNamespace(profile='p', snapshot_id='S', by_kind={'GapRecord': rows},
            resolved={'A'}, anchor_spans={'A': dict(startLine=1)}, records={'A': dict(kind='Anchor', artifact='ART')})
        result = {r['id']: r for r in registered_gaps(model)}
        self.assertEqual([result[k]['group'] for k in ('G1', 'G2', 'G3', 'G4', 'G5')],
                         ['spec_missing', 'basis_unconfirmed', 'conflict', 'basis_unconfirmed', 'other'])
        self.assertTrue(result['G4']['scopeIncomplete'])
        self.assertEqual(result['G4']['gapKind'], 'spec_missing')
        self.assertEqual(result['G1']['anchors']['A']['artifact'], 'ART')
        self.assertTrue(all(r['formal'] for r in result.values()))
        rows[0]['profileId'] = 'other'
        rows[1]['lifecycle'] = 'deprecated'
        self.assertEqual({r['id'] for r in registered_gaps(model)}, {'G3', 'G4', 'G5'})


if __name__ == '__main__':
    unittest.main()
