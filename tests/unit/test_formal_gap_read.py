"""REM-026: registered gap kinds remain distinct, including incomplete search scope."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.combination.formal_gap_read import registered_gaps


class FormalGapReadTest(unittest.TestCase):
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
