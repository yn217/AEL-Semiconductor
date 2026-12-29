"""#115: real responses of the source/context read routes must satisfy the documented schemas."""
import json
import sys
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
import time
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path, status, method='get'):
    schema = API['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class SourceReadResponses(unittest.TestCase):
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

    def get(self, path):
        request = Request(self.base + path, headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def post(self, path, body, confirm=True):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                   'Origin': self.base}
        if confirm:
            headers['X-SAEL-Confirm'] = 'yes'
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method='POST')
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def src(self, artifact):
        return self.model.sources[artifact].hash

    def check(self, path, query):
        status, body = self.get(path + query)
        self.assertEqual(status, 200, body)
        validator(path, 200).validate(body)
        return body

    def test_source_preview_and_columns(self):
        h = self.src('ART-RTL')
        rows = self.check('/api/v1/source-preview', f'?artifact=ART-RTL&hash={h}&first=1')
        self.assertTrue(rows['rows'])
        cols = self.check('/api/v1/source-columns', f'?artifact=ART-RTL&hash={h}&line=26&column=3')
        self.assertTrue(cols['text'])

    def test_source_search_hits_and_empty(self):
        h = self.src('ART-RTL')
        hit = self.check('/api/v1/source-search', f'?artifact=ART-RTL&hash={h}&term=full')
        self.assertTrue(hit['items'])
        none = self.check('/api/v1/source-search', f'?artifact=ART-RTL&hash={h}&term=zzzznotthere')
        self.assertEqual(none['items'], [])

    def test_sv_context_and_definition(self):
        h = self.src('ART-RTL')
        ctx = self.check('/api/v1/sv-context', f'?artifact=ART-RTL&hash={h}&first=1')
        self.assertEqual(set(ctx), {'block', 'string'})
        request = Request(self.base + f'/api/v1/sv-context?artifact=ART-RTL&hash={h}&first=1',
                          headers={'X-SAEL-Session': self.state.token})
        with urlopen(request, timeout=10) as response:
            self.assertRegex(response.headers['Server-Timing'], r'^sv-context;dur=\d+(\.\d+)?$')
        found = self.check('/api/v1/sv-definition', f'?artifact=ART-RTL&hash={h}&line=26&column=10')
        self.assertIsNotNone(found)
        self.assertEqual(self.check('/api/v1/sv-definition', f'?artifact=ART-RTL&hash={h}&line=1&column=1'), None)

    def test_deferred_definition_returns_running_then_shared_result(self):
        release, started = Event(), Event()
        calls = []
        def compute(*_args):
            calls.append(1)
            started.set()
            release.wait(5)
            return {"name": "clk", "span": dict(startLine=1, startColumn=1, endLine=1, endColumn=4)}
        path = f'/api/v1/sv-definition?artifact=ART-RTL&hash={self.src("ART-RTL")}&line=26&column=10&deferred=1'
        try:
            with patch('sv_adapter.definition_in_profile', side_effect=compute):
                status, body = self.get(path)
                self.assertEqual(status, 202)
                validator('/api/v1/sv-definition', 202).validate(body)
                self.assertTrue(started.wait(2))
                self.assertEqual(self.get(path)[0], 202)
                release.set()
                deadline = time.monotonic() + 3
                while True:
                    status, body = self.get(path)
                    if status == 200:
                        break
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.01)
                validator('/api/v1/sv-definition', 200).validate(body)
                self.assertEqual(len(calls), 1)
        finally:
            release.set()

    def test_markdown_context_outside_a_fence_is_null(self):
        # sync_fifo's spec has no fenced code, so only the null form is exercised against a real response.
        self.assertIsNone(self.check('/api/v1/markdown-context', f'?artifact=ART-SPEC&hash={self.src("ART-SPEC")}&first=1'))
        blocks = self.check('/api/v1/markdown-context',
                            f'?artifact=ART-SPEC&hash={self.src("ART-SPEC")}&first=1&blocks=1')
        self.assertEqual(blocks, {"fence": None, "comment": False})

    def test_schemas_accept_the_documented_forms_and_reject_others(self):
        md = validator('/api/v1/markdown-context', 200)
        self.assertTrue(md.is_valid(['`', 3]))     # shape taken from source_index.markdown_fence, not from a fixture
        self.assertFalse(md.is_valid(['`']))
        self.assertFalse(md.is_valid({'char': '`'}))
        defn = validator('/api/v1/sv-definition', 200)
        self.assertFalse(defn.is_valid({'name': 'x'}))
        self.assertFalse(defn.is_valid({'name': 'x', 'span': {'startLine': 0, 'startColumn': 1, 'endLine': 1, 'endColumn': 1}}))
        self.assertFalse(validator('/api/v1/source-preview', 200).is_valid({'rows': 'x', 'truncated': []}))
        self.assertTrue(validator('/api/v1/source-preview', 200).is_valid({'rows': ['a'], 'truncated': [3]}))
        self.assertFalse(validator('/api/v1/source-preview', 200).is_valid({'rows': ['a'], 'truncated': ['x']}))
        self.assertTrue(validator('/api/v1/source-search', 200).is_valid({'items': [], 'next': {'line': 2, 'column': 1}}))
        self.assertFalse(validator('/api/v1/source-search', 200).is_valid({'items': [], 'next': 'cursor'}))
        self.assertTrue(validator('/api/v1/source-columns', 200).is_valid({'text': 'x', 'next': 81}))
        self.assertFalse(validator('/api/v1/source-columns', 200).is_valid({'text': 'x', 'next': 'y'}))
        self.assertFalse(validator('/api/v1/source-search', 200).is_valid({'items': [{'line': 1}], 'next': None}))


if __name__ == '__main__':
    unittest.main()
