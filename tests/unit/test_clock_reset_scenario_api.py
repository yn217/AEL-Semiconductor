import json
import shutil
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import model_loader
import serve
from test_clock_reset_domain_model import GOOD

ROOT = Path(__file__).resolve().parents[2]


class ClockResetScenarioApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = Path(cls.tmp.name) / 'project'
        shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        model = cls.state.publish(model_loader.load(project))
        # Synthetic candidate records are injected into this test snapshot only.
        for kind in ('ClockDomain', 'ResetDomain'):
            record = dict(GOOD[kind], snapshotId=model.snapshot_id, profileId=model.profile)
            model.by_kind.setdefault(kind, []).append(record)
        cls.snapshot = model.snapshot_id

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = project, cls.state
        Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}/api/clock-reset-analysis/{cls.snapshot}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def get(self, **params):
        try:
            with urlopen(Request(self.base + '?' + urlencode(params), headers={'X-SAEL-Session': self.state.token}), timeout=15) as r:
                return r.status, json.load(r)
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def test_stopped_clock_and_running_edges_remain_hypothetical(self):
        base = dict(mode='func', reset='RD-1', target='clk_a')
        status, stopped = self.get(**base, state='stopped', edges=0)
        self.assertEqual(status, 200)
        self.assertEqual((stopped['scenario']['status'], stopped['scenario']['completion']), ('hypothetical', 'pending'))
        self.assertFalse(stopped['rtlEvidenceSupplied'])
        _, running = self.get(**base, state='running', edges=2)
        self.assertEqual(running['scenario']['completion'], 'complete')
        _, unknown = self.get(**base, state='running')
        self.assertEqual(unknown['scenario']['completion'], 'unknown')

    def test_invalid_scope_and_query_are_not_evidence(self):
        status, result = self.get(mode='func', reset='RD-1', target='missing', state='stopped', edges=0)
        self.assertEqual((status, result['scenario']['reason']), (200, 'reset_target_not_declared'))
        _, result = self.get(mode='func', reset='RD-1', target='clk_a', state='stopped', edges=2)
        self.assertEqual(result['scenario']['reason'], 'invalid_scenario')
        self.assertEqual(self.get(mode='func', reset='RD-1')[0], 400)
        self.assertEqual(self.get(mode='func', reset='RD-1', target='clk_a', state='running', edges='-1')[0], 400)


if __name__ == '__main__':
    unittest.main()
