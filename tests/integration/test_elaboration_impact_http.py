"""#173 / REM-032: /api/elaboration reports which stored instances a source change can have invalidated, by comparing the
newest snapshot with the previous snapshot's cached elaboration. Real fixture, real HTTP."""
import json
import shutil
import sys
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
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

    def test_background_job_publishes_result_for_same_snapshot(self):
        snapshot = self.state.versions[0].snapshot_id
        headers = {'Origin': self.base, 'X-SAEL-Session': self.state.token, 'X-SAEL-Confirm': 'yes',
                   'Content-Type': 'application/json'}
        request = Request(self.base + '/api/v1/elaboration/jobs', headers=headers,
                          data=json.dumps({'snapshotId': snapshot}).encode())
        with urlopen(request, timeout=10) as response:
            job = json.loads(response.read())['data']
        deadline = time.monotonic() + 30
        while job['state'] in ('queued', 'running') and time.monotonic() < deadline:
            time.sleep(.1)
            request = Request(self.base + '/api/v1/elaboration/jobs/' + job['jobId'] + '?snapshot=' + snapshot,
                              headers={'X-SAEL-Session': self.state.token})
            with urlopen(request, timeout=10) as response:
                job = json.loads(response.read())['data']
        self.assertEqual(job['state'], 'completed')
        self.assertTrue(self.elaborate(snapshot)['items'])

    def test_failed_job_separates_unresolved_from_unselected(self):
        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        source = rtl.read_text(encoding='utf-8')
        position = source.rfind('endmodule')
        self.assertGreater(position, 0)
        rtl.write_text(source[:position] + '\nimport missing_pkg::*;\n'
                       'if (0) begin : unused_branch wire ignored_signal; end\n'
                       + source[position:], encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        snapshot = self.state.versions[0].snapshot_id
        headers = {'Origin': self.base, 'X-SAEL-Session': self.state.token, 'X-SAEL-Confirm': 'yes',
                   'Content-Type': 'application/json'}
        request = Request(self.base + '/api/v1/elaboration/jobs', headers=headers,
                          data=json.dumps({'snapshotId': snapshot}).encode())
        with urlopen(request, timeout=10) as response:
            job = json.loads(response.read())['data']
        deadline = time.monotonic() + 30
        while job['state'] in ('queued', 'running') and time.monotonic() < deadline:
            time.sleep(.1)
            request = Request(self.base + '/api/v1/elaboration/jobs/' + job['jobId'] + '?snapshot=' + snapshot,
                              headers={'X-SAEL-Session': self.state.token})
            with urlopen(request, timeout=10) as response:
                job = json.loads(response.read())['data']
        self.assertEqual(job['state'], 'failed')
        self.assertEqual(job['errorCode'], 'not_publishable')
        self.assertEqual(len(job['configDigest']), 64)
        self.assertTrue(any(s['kind'] == 'package' and s['name'] == 'missing_pkg' for s in job['unresolved']))
        self.assertEqual(job['unresolvedTotal'], len(job['unresolved']))
        self.assertTrue(any(s['kind'] == 'package' and s['name'] == 'missing_pkg' for s in job['failedScopes']))
        self.assertTrue(any(s['name'] == 'unused_branch' for s in job['unselected']))
        self.assertFalse(any(s.get('name') == 'unused_branch' for s in job['failedScopes']))
        self.assertIsNone(getattr(self.state.versions[0], 'elaboration_result', None))

    def test_changed_profile_publishes_new_result_without_comparing_old_hierarchy(self):
        old = self.state.versions[0]
        first = self.elaborate(old.snapshot_id)
        config = self.project / 'sael.project.yaml'
        data = json.loads(config.read_text(encoding='utf-8'))
        data['profiles'][0]['parameterOverrides']['WIDTH'] = '16'
        config.write_text(json.dumps(data), encoding='utf-8')
        current = model_loader.load(self.project)
        self.state.publish(current)
        second = self.elaborate(current.snapshot_id)
        self.assertEqual(second['status'], 'elaborated')
        self.assertNotEqual(first['configDigest'], second['configDigest'])
        self.assertNotEqual(first['configParts']['parameters'], second['configParts']['parameters'])
        self.assertNotEqual(first['items'][0]['parameters'], second['items'][0]['parameters'])

    def test_background_impact_reuses_worker_input(self):
        baseline = self.state.versions[0]
        self.elaborate(baseline.snapshot_id)
        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf-8') + '\n// new revision\n', encoding='utf-8')
        current = model_loader.load(self.project)
        self.state.publish(current)
        job = self.state.elaboration_jobs.start(current, baseline=baseline)
        deadline = time.monotonic() + 30
        while job['state'] in ('queued', 'running') and time.monotonic() < deadline:
            time.sleep(.1)
            job = self.state.elaboration_jobs.get(job['jobId'], current.snapshot_id)
        self.assertEqual(job['state'], 'completed')
        with patch('elaboration.payload', side_effect=AssertionError('unexpected source reread')):
            result = self.elaborate(current.snapshot_id)
        self.assertEqual(result['impact']['baselineSnapshotId'], baseline.snapshot_id)
        self.assertTrue(result['impact']['changedFiles'])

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
        if impact['scope'] == 'instances':
            self.assertEqual(impact['connectionPathsTotal'], len(impact['connectionPaths']))
            self.assertTrue(set(impact['connectionPaths']) <= paths)

        self.assertEqual(self.elaborate(second_id)['impact']['changedFiles'], impact['changedFiles'])  # cached, stable
        # The older snapshot has nothing newer to be judged against: no impact is reported for it (no reversed direction).
        self.assertIsNone(self.elaborate(first_id)['impact'])
        # Paging through the items does not recompute or repeat the impact.
        request = Request(self.base + '/api/elaboration/' + second_id + '?offset=50', headers={'X-SAEL-Session': self.state.token})
        with urlopen(request, timeout=60) as response:
            self.assertIsNone(json.loads(response.read())['impact'])

    def test_listed_paths_are_capped_but_totals_stay_exact(self):
        first_id = self.state.versions[0].snapshot_id
        paths = {row['path'] for row in self.elaborate(first_id)['items']}
        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf-8') + '\n// edit\n', encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        real = serve.IMPACT_PATH_LIMIT
        serve.IMPACT_PATH_LIMIT = 1
        self.addCleanup(setattr, serve, 'IMPACT_PATH_LIMIT', real)
        impact = self.elaborate(self.state.versions[0].snapshot_id)['impact']
        self.assertEqual(len(impact['affectedPaths']) + len(impact['unaffectedPaths']) <= 2, True)
        self.assertLessEqual(len(impact['affectedPaths']), 1)
        self.assertEqual(impact['affectedPathsTotal'] + impact['unaffectedPathsTotal'], len(paths))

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

    def test_sync_elaboration_refuses_result_of_another_profile(self):
        import elaboration
        self.elaborate(self.state.versions[0].snapshot_id)
        rtl = self.project / 'rtl' / 'sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf-8') + '\n// second revision\n', encoding='utf-8')
        self.state.publish(model_loader.load(self.project))
        second = self.state.versions[0]
        real_run = elaboration.run

        def other_profile(model, **kwargs):
            result = real_run(model, **kwargs)
            result['configParts'] = dict(result['configParts'], defines={'X': '1'})
            return result

        request = Request(self.base + '/api/elaboration/' + second.snapshot_id, headers={'X-SAEL-Session': self.state.token})
        with patch('elaboration.run', side_effect=other_profile):
            with self.assertRaises(HTTPError) as refused:
                urlopen(request, timeout=60)
        self.assertEqual(refused.exception.code, 409)
        self.assertIsNone(getattr(second, 'elaboration_result', None))


if __name__ == '__main__':
    unittest.main()
