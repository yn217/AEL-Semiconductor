"""#173 / REM-032: /api/elaboration reports which stored instances a source change can have invalidated, by comparing the
newest snapshot with the previous snapshot's cached elaboration. Real fixture, real HTTP."""
import json
import shutil
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


class ElaborationImpactHttp(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'sync_fifo'
        shutil.copytree(ROOT / 'examples' / 'sync_fifo', self.project)
        self.state = serve.State(SimpleNamespace(project=self.project, profile=None, server_port=8765,
                                                 task_providers=(), task_adapters={}, external_send_enabled=False))
        self.state.publish(model_loader.load(self.project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.project, self.server.state = self.project, self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def elaborate(self, snapshot):
        request = Request(self.base + '/api/elaboration/' + snapshot, headers={'X-SAEL-Session': self.state.token})
        with urlopen(request, timeout=60) as response:
            return json.loads(response.read())

    def test_impact_needs_a_previous_elaboration_and_names_what_changed(self):
        first_id = self.state.versions[0].snapshot_id
        first = self.elaborate(first_id)
        self.assertIsNone(first['impact'])                         # no earlier snapshot: nothing to compare with
        self.assertTrue(first['items'])

        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf-8') + '\n// changed after the first elaboration\n', encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        second_id = self.state.versions[0].snapshot_id
        self.assertNotEqual(second_id, first_id)
        self.assertEqual(len(self.state.versions), 2)

        second = self.elaborate(second_id)
        impact = second['impact']
        self.assertIsNotNone(impact)
        self.assertEqual(impact['baselineSnapshotId'], first_id)
        self.assertEqual(impact['changedParts'], ['sources'])
        self.assertTrue(impact['changedFiles'])
        self.assertIn(impact['scope'], ('instances', 'all'))
        paths = {row['path'] for row in first['items']}
        self.assertTrue(set(impact['affectedPaths']) <= paths)
        self.assertEqual(impact['affectedPathsTotal'] + impact['unaffectedPathsTotal'], len(paths))
        self.assertTrue(impact['affectedPaths'])                    # the edited file defines the top instance

        # Elaborating the older snapshot again compares against the newer one and reports its own difference.
        unchanged = self.elaborate(second_id)
        self.assertEqual(unchanged['impact']['changedFiles'], impact['changedFiles'])  # cached, stable

    def test_identical_sources_report_scope_none(self):
        first_id = self.state.versions[0].snapshot_id
        self.elaborate(first_id)
        spec = self.project / 'specs' / 'fifo.md'                          # a new snapshot with the same RTL
        spec.write_text(spec.read_text(encoding='utf-8') + '\n', encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        second_id = self.state.versions[0].snapshot_id
        self.assertNotEqual(second_id, first_id)
        impact = self.elaborate(second_id)['impact']
        self.assertEqual(impact['scope'], 'none')
        self.assertEqual(impact['changedFiles'], [])


if __name__ == '__main__':
    unittest.main()
