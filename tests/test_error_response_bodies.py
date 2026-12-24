"""#115: real 4xx responses from many routes carry the documented Error body.

Scope: replies produced by Handler.error(). Not covered: the selection-page 429 bare {state} (see
test_browse_range_responses), stock BaseHTTPRequestHandler HTML pages (414/431/501, undocumented), and 500/503/429 bodies."""
import json
import subprocess
import sys
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
ERROR = Draft202012Validator(dict(API['components']['schemas']['Error'], components=API['components']))


class ErrorResponseBodies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name) / 'project'
        subprocess.run([sys.executable, str(ROOT / 'sael.py'), 'init', '--root', str(root)],
                       check=True, capture_output=True)
        cls.state = serve.State(SimpleNamespace(project=root, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        cls.model = cls.state.publish(model_loader.load(root))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = root, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.tmp.cleanup()

    def call(self, method, path, body=None, *, session=True, confirm=True):
        headers = {}
        if session:
            headers['X-SAEL-Session'] = self.state.token
        data = None
        if body is not None:
            headers.update({'Content-Type': 'application/json', 'Origin': self.base})
            if confirm:
                headers['X-SAEL-Confirm'] = 'yes'
            data = json.dumps(body).encode()
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers, method=method), timeout=30) as r:
                return r.status, r.headers.get_content_type(), json.loads(r.read())
        except HTTPError as error:
            return error.code, error.headers.get_content_type(), json.loads(error.read())

    def check(self, expected, *args, **kwargs):
        status, media, body = self.call(*args, **kwargs)
        self.assertEqual(status, expected, body)
        self.assertEqual(media, 'application/json')
        ERROR.validate(body)
        self.assertEqual(body['code'], str(expected))
        self.assertEqual(body['retryable'], expected == 409)    # only snapshot/conflict errors are retryable
        return body

    def test_real_errors_of_each_status_validate_against_the_error_schema(self):
        snap = self.model.snapshot_id
        self.check(400, 'GET', f'/api/v1/rtl-candidates?snapshot={snap}&bogus=1')
        self.check(404, 'GET', f'/api/v1/sdc/{snap}/ART-NONE')
        self.check(409, 'GET', f'/api/browse/{"a" * 64}/source-map?artifact=ART-X&first=1&last=3')
        self.check(409, 'POST', '/api/v1/spec-import', {'snapshotId': 'a' * 64, 'files': ['specs/x.md']})
        self.check(422, 'POST', '/api/v1/spec-import', {'snapshotId': snap, 'files': ['../x.md']})
        self.check(403, 'POST', '/api/v1/spec-import', {'snapshotId': snap, 'files': ['specs/x.md']}, confirm=False)

    def test_missing_session_is_rejected_with_the_error_body(self):
        status, media, body = self.call('GET', f'/api/v1/sdc/{self.model.snapshot_id}/ART-NONE', session=False)
        self.assertIn(status, (401, 403))
        ERROR.validate(body)

    def test_documented_codes_cover_the_codes_sampled_here(self):
        documented = {code for methods in API['paths'].values() for op in methods.values() if isinstance(op, dict)
                      for code in op.get('responses', {})}
        self.assertLessEqual({'400', '401', '403', '404', '409', '422', '429', '503'}, documented)

    def test_schema_rejects_malformed_error_bodies(self):
        good = {'code': '409', 'message': 'm', 'diagnosticId': 'abc', 'retryable': True, 'details': {}}
        self.assertTrue(ERROR.is_valid(good))
        for bad in (dict(good, code=409), {k: v for k, v in good.items() if k != 'details'}, dict(good, extra=1)):
            self.assertFalse(ERROR.is_valid(bad))


if __name__ == '__main__':
    unittest.main()
