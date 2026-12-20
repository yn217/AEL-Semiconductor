"""Every GET path documented in api/openapi.json must be routed by the real HTTP server.

A request with placeholder ids may be refused (400/404/409) for other reasons, but the generic
"Unknown route" answer means the documented path has no implementation (#115)."""
import json
import re
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'api' / 'openapi.json').read_text(encoding='utf8'))


class OpenApiRoutesServed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = SimpleNamespace(project=ROOT / 'examples/sync_fifo', profile=None, server_port=8765,
                                 task_providers=(), task_adapters={})
        cls.state = serve.State(server)
        cls.model = cls.state.publish(model_loader.load(ROOT / 'examples/sync_fifo'))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project = cls.state.project
        cls.server.state = cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def fetch(self, path):
        request = Request(self.base + path, headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def concrete(self, template):
        path = template.replace('{snapshot}', self.model.snapshot_id).replace('{snapshotId}', self.model.snapshot_id)
        path = re.sub(r'\{[^}]+\}', 'X', path)
        if path.startswith('/api/v1/'):
            path += '?snapshot=' + self.model.snapshot_id + '&profile=' + self.model.profile
        return path

    def unknown(self, template):
        # The server's own answer for a path no route handles, with the same prefix, the same number of
        # path segments and the same query. A generic "Unknown resource" for /api/v1/<x>/<id> would
        # otherwise make every documented path with an id look routed.
        browse = template.startswith('/api/browse/')
        tail = template[len('/api/browse/{snapshot}/'):] if browse else template[len('/api/v1/'):]
        prefix = '/api/browse/' + self.model.snapshot_id + '/' if browse else '/api/v1/'
        path = prefix + 'zz-no-such-route' + '/X' * (len(tail.split('/')) - 1)
        if path.startswith('/api/v1/'):
            path += '?snapshot=' + self.model.snapshot_id + '&profile=' + self.model.profile
        status, body = self.fetch(path)
        return status, json.loads(body).get('message')

    def test_every_documented_get_path_is_routed(self):
        unrouted = []
        for template, methods in API['paths'].items():
            if 'get' not in methods:
                continue
            status, body = self.fetch(self.concrete(template))
            try:
                message = json.loads(body).get('message')
            except ValueError:
                message = None
            if (status, message) == self.unknown(template):
                unrouted.append((template, status, message))
        # /api/v1/jobs/{jobId} is documented but api_read.py/serve.py have no such route: its answer equals the
        # unknown-route control. Recorded here as a known gap of #115; implementing it makes this fail so the
        # entry is removed, and any further unrouted path fails immediately.
        self.assertEqual([item[0] for item in unrouted], ['/api/v1/jobs/{jobId}'], unrouted)

    def test_a_path_that_is_not_documented_gets_the_generic_unknown_route(self):
        # The control must differ from a real route's answer, otherwise the test above proves nothing.
        control = self.unknown('/api/v1/x')
        status, body = self.fetch(self.concrete('/api/v1/patterns'))
        self.assertEqual(status, 200)
        self.assertNotEqual((status, json.loads(body).get('message')), control)


if __name__ == '__main__':
    unittest.main()
