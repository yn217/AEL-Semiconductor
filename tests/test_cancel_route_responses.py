"""#115: real responses of the cancel routes must satisfy the schemas documented in api/openapi.json."""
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path, status):
    schema = API['paths'][path]['post']['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class CancelRouteResponses(unittest.TestCase):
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

    def test_source_search_cancel_matches_the_documented_200(self):
        path = '/api/v1/source-search/cancel'
        status, body = self.post(path, {'searchId': 'a' * 32})
        self.assertEqual(status, 200, body)
        validator(path, 200).validate(body)
        self.assertIs(body['data']['canceled'], True)

    def test_matrix_cancel_matches_the_documented_200_and_409(self):
        path = '/api/v1/matrix/cancel'
        model = self.state.versions[0]
        self.assertIsNone(model.browse, 'without a browse index the documented 409 applies')
        self.assertEqual(self.post(path, {'snapshotId': model.snapshot_id, 'searchId': 'b' * 32})[0], 409)
        cancelled = []
        browse = SimpleNamespace(matrix_searches=SimpleNamespace(cancel=cancelled.append))
        with patch.object(model, 'browse', browse):
            status, body = self.post(path, {'snapshotId': model.snapshot_id, 'searchId': 'b' * 32})
        self.assertEqual(cancelled, ['b' * 32])
        self.assertEqual(status, 200, body)
        validator(path, 200).validate(body)
        self.assertIs(body['data']['canceled'], True)
        status, _ = self.post(path, {'snapshotId': '0' * 64, 'searchId': 'b' * 32})
        self.assertEqual(status, 409)

    def test_index_cancel_without_an_active_job_is_the_documented_409(self):
        status, body = self.post('/api/v1/index/cancel', {'jobId': 'INDEXJOB-' + 'A' * 32})
        self.assertEqual(status, 409, body)
        self.assertIn('409', API['paths']['/api/v1/index/cancel']['post']['responses'])

    def test_index_cancel_of_a_running_job_matches_the_documented_202(self):
        import threading
        path = '/api/v1/index/cancel'
        job_id = 'INDEXJOB-' + 'C' * 32
        flag = threading.Event()
        jobs = {job_id: {'state': 'running', 'message': ''}}
        with patch.object(self.state, 'busy', True), patch.object(self.state, 'index_cancel', flag), \
                patch.object(self.state, 'index_job_id', job_id), patch.object(self.state, 'index_jobs', jobs):
            status, body = self.post(path, {'jobId': job_id})
        self.assertEqual(status, 202, body)
        validator(path, 202).validate(body)
        self.assertEqual(body['data'], {'jobId': job_id, 'state': 'cancelling'})
        self.assertTrue(flag.is_set())

    def test_waveform_cancel_unknown_vcd_is_the_documented_404(self):
        status, body = self.post('/api/v1/waveform/cancel',
                                 {'snapshotId': self.model.snapshot_id, 'artifactId': 'ART-NO-SUCH-VCD'})
        self.assertEqual(status, 404, body)

    def test_waveform_cancel_of_a_registered_vcd_matches_the_documented_200(self):
        import waveform
        path = '/api/v1/waveform/cancel'
        source = SimpleNamespace(path=Path('wave.vcd'))
        with patch.dict(self.model.sources, {'ART-FAKE-VCD': source}), \
                patch.object(waveform.jobs, 'cancel') as cancel:
            status, body = self.post(path, {'snapshotId': self.model.snapshot_id, 'artifactId': 'ART-FAKE-VCD'})
        self.assertEqual(status, 200, body)
        validator(path, 200).validate(body)
        cancel.assert_called_once()

    def test_invalid_bodies_and_missing_confirmation_are_rejected(self):
        self.assertEqual(self.post('/api/v1/source-search/cancel', {'searchId': 'zz'})[0], 400)
        self.assertEqual(self.post('/api/v1/source-search/cancel', {'searchId': 'a' * 32}, confirm=False)[0], 403)

    def test_documented_success_schemas_reject_wrong_shapes(self):
        wrong = {'/api/v1/source-search/cancel': (200, {'data': {'canceled': False}}),
                 '/api/v1/matrix/cancel': (200, {'canceled': True}),
                 '/api/v1/waveform/cancel': (200, {'data': {'canceling': True}}),
                 '/api/v1/index/cancel': (202, {'data': {'jobId': 'x', 'state': 'running'}})}
        for path, (status, body) in wrong.items():
            with self.subTest(path):
                self.assertFalse(validator(path, status).is_valid(body))


if __name__ == '__main__':
    unittest.main()
