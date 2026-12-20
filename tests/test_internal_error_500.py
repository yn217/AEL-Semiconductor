"""#115: an uncaught bug in a GET or POST handler reaches the client as the documented 500 Error body."""
import json
import sys
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from contextlib import redirect_stderr
from threading import Thread
from types import SimpleNamespace
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from jsonschema import Draft202012Validator

API = json.loads((ROOT / 'api' / 'openapi.json').read_text(encoding='utf8'))


class InternalError(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        import shutil
        project = Path(cls.tmp.name) / 'p'
        shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        cls.model = cls.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_a):
                pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = project, cls.state
        Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def call(self, method, path, body=None):
        headers = {'X-SAEL-Session': self.state.token}
        data = None
        if method == 'POST':
            headers.update({'Content-Type': 'application/json', 'Origin': self.base, 'X-SAEL-Confirm': 'yes'})
            data = json.dumps(body).encode()
        try:
            with redirect_stderr(StringIO()) as err, urlopen(Request(self.base + path, data=data, headers=headers,
                                                                  method=method), timeout=30) as r:
                return r.status, json.loads(r.read()), err.getvalue()
        except HTTPError as e:
            return e.code, json.loads(e.read()), ''

    def test_get_bug_becomes_500_error_body_without_internals(self):
        snap = self.model.snapshot_id
        with mock.patch.object(serve.State, 'generic_job', side_effect=TypeError('SECRET internal detail')):
            status, body, _ = self.call('GET', f'/api/v1/jobs/TASKJOB-X?snapshot={snap}&profile={self.model.profile}')
        self.assertEqual(status, 500)
        Draft202012Validator(dict(API['components']['schemas']['Error'], components=API['components'])).validate(body)
        self.assertEqual((body['code'], body['retryable']), ('500', False))
        self.assertNotIn('SECRET', json.dumps(body))

    def test_post_bug_becomes_500_error_body(self):
        with mock.patch('plan_assessments.submit', side_effect=AttributeError('SECRET')):
            status, body, _ = self.call('POST', '/api/v1/plan-assessment', dict(
                snapshotId=self.model.snapshot_id, requirementId='REQ-FIFO-001', acceptanceId='AC-01', viewpoint='FUNC',
                revision=0, action='draft', decision='applicable', reason='r', actor='a', sourceAnchorRefs=['ANC-SPEC-001']))
        self.assertEqual((status, body['code']), (500, '500'))
        self.assertNotIn('SECRET', json.dumps(body))

    def test_server_keeps_serving_and_expected_errors_keep_their_codes(self):
        self.assertEqual(self.call('GET', '/api/v1/jobs/NOPE?bogus=1')[0], 400)                  # still 400, not 500
        status, body, _ = self.call('GET', f'/api/v1/jobs/NOPE?snapshot={self.model.snapshot_id}&profile={self.model.profile}')
        self.assertEqual(status, 404)


if __name__ == '__main__':
    unittest.main()
