"""#115: the real review-export response must satisfy its documented schema, for every export kind."""
import json
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
PATH = '/api/v1/review-export'
OPERATION = API['paths'][PATH]['post']
SUCCESS = Draft202012Validator(dict(OPERATION['responses']['200']['content']['application/json']['schema'],
                                    components=API['components']))


class ReviewExportResponse(unittest.TestCase):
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

    def post(self, body, confirm=True):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json', 'Origin': self.base}
        if confirm:
            headers['X-SAEL-Confirm'] = 'yes'
        request = Request(self.base + PATH, data=json.dumps(body).encode(), headers=headers, method='POST')
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def body(self, **changes):
        return dict({'snapshotId': self.model.snapshot_id, 'requirements': ['REQ-FIFO-003'], 'kind': 'json'}, **changes)

    def test_every_kind_returns_the_documented_shape_and_its_own_format(self):
        def is_json(text):
            self.assertIn('requirements', json.loads(text))

        markers = {'json': is_json,
                   'csv': lambda text: self.assertTrue(text.startswith('snapshotId,profileId,recordType,requirementId')),
                   'markdown': lambda text: self.assertTrue(text.startswith('# SAEL レビュー')),
                   'html': lambda text: self.assertTrue(text.startswith('<!doctype html>'))}
        texts = {}
        for kind, check in markers.items():
            with self.subTest(kind):
                status, body = self.post(self.body(kind=kind))
                self.assertEqual(status, 200, body)
                SUCCESS.validate(body)
                self.assertEqual(body['data']['snapshotId'], self.model.snapshot_id)
                check(body['data']['text'])
                texts[kind] = body['data']['text']
        self.assertEqual(len(set(texts.values())), 4, 'each kind must render differently')

    def test_run_id_is_forwarded_and_validated(self):
        self.assertEqual(self.post(self.body(runId='NO-SUCH-RUN'))[0], 422)
        self.assertEqual(self.post(self.body(runId=5))[0], 400)

    def test_documented_error_statuses(self):
        self.assertEqual(self.post(self.body(kind='pdf'))[0], 400)
        self.assertEqual(self.post(self.body(requirements=[]))[0], 400)
        self.assertEqual(self.post(self.body(requirements=['R'] * 101))[0], 400)
        self.assertEqual(self.post(self.body(extra=1))[0], 400)
        self.assertEqual(self.post(self.body(snapshotId='0' * 64))[0], 409)
        self.assertEqual(self.post(self.body(requirements=['REQ-NO-SUCH']))[0], 422)
        self.assertEqual(self.post(self.body(), confirm=False)[0], 403)
        for code in ('400', '403', '409', '422'):
            self.assertIn(code, OPERATION['responses'])

    def test_schema_rejects_wrong_shapes(self):
        for wrong in ({'text': 'x', 'snapshotId': 's'}, {'data': {'text': '', 'snapshotId': 's'}},
                      {'data': {'text': 'x'}}):
            with self.subTest(wrong):
                self.assertFalse(SUCCESS.is_valid(wrong))


if __name__ == '__main__':
    unittest.main()
