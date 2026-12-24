"""#115: every real response shape of GET /api/v1/tasks/rtl/plans/{taskId} satisfies the documented schema."""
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from task_router import ProviderSpec

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
PATH = '/api/v1/tasks/rtl/plans/{taskId}'


def validator():
    schema = API['paths'][PATH]['get']['responses']['200']['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class Adapter:
    provider_id, model_id, is_local = 'LOCAL-MODEL', 'Local', True


class RtlPlanPageResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = ProviderSpec('LOCAL-MODEL', 'Local', frozenset({'propose_rtl_links'}), 2 * 1024 * 1024,
                            frozenset({'internal'}), is_local=True)
        project = ROOT / 'examples/sync_fifo'
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(spec,), task_adapters={'LOCAL-MODEL': Adapter()}, external_send_enabled=False))
        cls.model = cls.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = cls.state.project, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
        snap = cls.model.snapshot_id
        status, body = cls.call('POST', '/api/v1/tasks/rtl/plan-jobs',
            {'snapshotId': snap, 'artifactId': 'ART-RTL', 'requirementIds': ['REQ-FIFO-001']})
        job = body['data']['jobId']
        import time
        for _ in range(300):
            status, body = cls.call('GET', f'/api/v1/tasks/rtl/plan-jobs/{job}?snapshot={snap}', None)
            if body['data']['state'] in ('completed', 'failed', 'canceled'):
                break
            time.sleep(0.1)
        assert body['data']['state'] == 'completed', body
        cls.task = body['data']['result']['taskId']

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    @classmethod
    def call(cls, method, path, body):
        headers = {'X-SAEL-Session': cls.state.token}
        data = None
        if body is not None:
            headers.update({'Content-Type': 'application/json', 'Origin': cls.base, 'X-SAEL-Confirm': 'yes'})
            data = json.dumps(body).encode()
        try:
            with urlopen(Request(cls.base + path, data=data, headers=headers, method=method), timeout=30) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def get(self, query=''):
        return self.call('GET', f'/api/v1/tasks/rtl/plans/{self.task}?snapshot={self.model.snapshot_id}{query}', None)

    def test_assignment_summaries_match_the_schema(self):
        status, body = self.get()
        self.assertEqual(status, 200, body)
        validator().validate(body)
        self.assertGreaterEqual(body['data']['total'], 1)
        self.assertTrue(body['data']['items'][0]['executionAvailable'])
        self.assertIn('index', body['data']['items'][0])

    def test_assignment_ranges_and_unprocessed_ranges_match_the_schema(self):
        for query in ('&assignment=0', '&unprocessed=1', '&assignment=0&size=1&start=0'):
            status, body = self.get(query)
            self.assertEqual(status, 200, (query, body))
            validator().validate(body)
        status, body = self.get('&assignment=0')
        self.assertIn('rangeId', body['data']['items'][0])

    def test_schema_rejects_a_page_missing_required_fields_and_mixed_items(self):
        v = validator()
        for bad in ({'data': {'start': 0, 'total': 0}},
                    {'data': {'start': 0, 'total': 1, 'items': [{'index': 0}]}},
                    {'data': {'start': -1, 'total': 0, 'items': []}},
                    {'data': {'start': 0, 'total': 1, 'items': [{'rangeId': 'x'}]}}):
            self.assertFalse(v.is_valid(bad), bad)

    def test_invalid_pages_are_refused(self):
        self.assertEqual(self.get('&assignment=999')[0], 422)
        self.assertEqual(self.get('&assignment=0&unprocessed=1')[0], 422)
        self.assertEqual(self.get('&size=abc')[0], 400)
        self.assertEqual(self.call('GET', f'/api/v1/tasks/rtl/plans/TASK-NOPE?snapshot={self.model.snapshot_id}', None)[0], 409)


if __name__ == '__main__':
    unittest.main()
