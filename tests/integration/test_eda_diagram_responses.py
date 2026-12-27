"""#115: real responses of the EDA and diagram read routes must satisfy the documented schemas."""
import json
import sys
import unittest
from unittest.mock import patch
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


def validator(path, status, method='get'):
    schema = API['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class ArtifactReadResponses(unittest.TestCase):
    def test_diagram_selection_context_roundtrip(self):
        import diagram
        art = 'ART-FIFO-DIAGRAM'
        target = diagram.target(self.model, art, 'write_gate')
        request = dict(snapshotId=self.model.snapshot_id, profileId=self.model.profile,
                       diagramId=art, targets=[target, dict(target, profileId='other')])
        status, result = self.post('/api/v1/diagram/selection-resolve', request)
        self.assertEqual(status, 200, result)
        self.assertEqual(result['resolved'][0]['target'], target)
        self.assertTrue(result['resolved'][0]['links'][0]['anchors'])
        self.assertEqual(result['versionMismatch'][0]['profileId'], 'other')
        status, _ = self.post('/api/v1/diagram/selection-resolve', dict(request, profileId='other'))
        self.assertEqual(status, 409)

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

    def check(self, path_template, query, **ids):
        path = path_template.format(snapshotId=self.model.snapshot_id, **ids)
        status, body = self.get(path + query)
        self.assertEqual(status, 200, body)
        validator(path_template, 200).validate(body)
        return body

    def test_eda_report_page(self):
        body = self.check('/api/v1/eda/{snapshotId}', '')
        self.assertIsInstance(body['items'], list)

    def test_eda_diagnostics_page_and_bad_category(self):
        self.check('/api/v1/eda-diagnostics/{snapshotId}', '')
        status, body = self.get(f'/api/v1/eda-diagnostics/{self.model.snapshot_id}?category=nope')
        self.assertEqual(status, 400, body)

    def test_diagram_full_and_lookup_shapes_differ(self):
        path = '/api/v1/diagram/{snapshotId}/{artifactId}'
        full = self.check(path, '', artifactId='ART-FIFO-DIAGRAM')
        self.assertIn('svg', full)
        lookup = self.check(path, '?element=write_gate', artifactId='ART-FIFO-DIAGRAM')
        self.assertNotIn('svg', lookup)
        self.assertEqual(lookup['items'][0]['elementId'], 'write_gate')
        self.assertTrue(lookup['items'][0]['anchors'])
        self.assertEqual(self.check(path, '?element=nope', artifactId='ART-FIFO-DIAGRAM')['items'], [])

    def test_diagram_requirement_lookup_returns_element_ids(self):
        path = '/api/v1/diagram/{snapshotId}/{artifactId}'
        body = self.check(path, '?requirement=REQ-FIFO-003-A', artifactId='ART-FIFO-DIAGRAM')
        self.assertIn('write_gate', body['items'])
        self.assertTrue(all(isinstance(item, str) for item in body['items']))
        self.assertFalse(validator(path, 200).is_valid({'stale': False, 'items': [1]}))

    def test_the_schemas_reject_the_other_shape(self):
        path = '/api/v1/diagram/{snapshotId}/{artifactId}'
        v = validator(path, 200)
        self.assertFalse(v.is_valid({'stale': False}))
        self.assertFalse(v.is_valid({'svg': '<svg/>'}))
        self.assertFalse(validator('/api/v1/eda/{snapshotId}', 200).is_valid({'items': []}))


if __name__ == '__main__':
    unittest.main()
