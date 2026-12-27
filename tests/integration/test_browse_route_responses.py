"""#115: real responses of the browse routes (large-project mode) must satisfy the documented schemas."""
import json
import sys
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import browse
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path, status, method='get'):
    schema = API['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class BrowseRouteResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = SimpleNamespace(project=ROOT / 'examples/sync_fifo', profile=None, server_port=8765,
                                 task_providers=(), task_adapters={})
        # The browse index exists only for large projects; force it on for the small fixture.
        cls.eager_limit = serve.EAGER_LIMIT
        cls.addClassCleanup(setattr, serve, 'EAGER_LIMIT', cls.eager_limit)
        serve.EAGER_LIMIT = 0
        # anchor-page reads the per-artifact anchor index, which is built only in lazy-anchor (very large) mode.
        cls.addClassCleanup(setattr, browse, 'LAZY_ANCHOR_LIMIT', browse.LAZY_ANCHOR_LIMIT)
        browse.LAZY_ANCHOR_LIMIT = 0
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
        serve.EAGER_LIMIT = cls.eager_limit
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

    R, A = 'REQ-FIFO-003-A', 'ANC-RTL-WR-ACCEPT'

    def check(self, template, **ids):
        path = template.format(snapshot=self.model.snapshot_id, **ids)
        query = ids.pop('query', '')
        status, body = self.get(path + query)
        self.assertEqual(status, 200, body)
        validator(template, 200).validate(body)
        return body

    def test_anchor_record(self):
        body = self.check('/api/browse/{snapshot}/anchor/{anchor}', anchor=self.A)
        self.assertEqual(body['id'], self.A)
        self.assertEqual(body['artifact'], 'ART-RTL')

    def test_decision_draft_read_contract(self):
        route = '/api/v1/decision-draft'
        status, body = self.get(route + '?snapshot=' + self.model.snapshot_id)
        self.assertEqual(status, 200, body)
        validator(route, 200).validate(body)
        self.assertEqual(body['status'], 'draft')
        status, _ = self.get(route + '?snapshot=' + '0' * 64)
        self.assertEqual(status, 409)

    def test_decision_draft_write_contract_and_conflict(self):
        route = '/api/v1/decision-draft'
        with TemporaryDirectory() as tmp, patch('decision_drafts._path', return_value=Path(tmp) / 'draft.sqlite'):
            status, context = self.get(route + '?snapshot=' + self.model.snapshot_id)
            self.assertEqual(status, 200)
            body = dict(snapshotId=self.model.snapshot_id, baseDigest=context['baseDigest'],
                        revision=0, table=context['table'], reason='Review candidate')
            status, result = self.post(route, body)
            self.assertEqual(status, 200, result)
            validator(route, 200, 'post').validate(result)
            self.assertEqual(result['revision'], 1)
            status, _ = self.post(route, body)
            self.assertEqual(status, 409)

    def test_interaction_draft_write_contract_and_conflict(self):
        route = '/api/v1/interaction-draft'
        with TemporaryDirectory() as tmp, patch('interaction_drafts._path', return_value=Path(tmp) / 'draft.sqlite'):
            status, context = self.get(route + '?snapshot=' + self.model.snapshot_id)
            self.assertEqual(status, 200)
            validator(route, 200).validate(context)
            body = dict(snapshotId=self.model.snapshot_id, baseDigest=context['baseDigest'],
                        revision=0, table=context['table'], reason='Review candidate')
            status, result = self.post(route, body)
            self.assertEqual(status, 200, result)
            validator(route, 200, 'post').validate(result)
            status, _ = self.post(route, body)
            self.assertEqual(status, 409)
            status, page = self.get('/api/v1/interaction-preview?' +
                f'snapshot={self.model.snapshot_id}&row=0&col=0&size=3&relation=same_edge&draft=1')
            self.assertEqual(status, 200, page)
            self.assertEqual(page['title'], context['table']['title'])

    def test_impact_and_reasons(self):
        impact = self.check('/api/browse/{snapshot}/impact/{requirement}', requirement=self.R)
        self.assertTrue(impact['targets'])
        reasons = self.check('/api/browse/{snapshot}/impact-reasons/{requirement}', requirement=self.R, query=f'?anchor={self.A}')
        self.assertEqual(reasons['start'], 0)

    def test_impact_anchor_is_a_boolean(self):
        self.assertIs(self.check('/api/browse/{snapshot}/impact-anchor/{requirement}', requirement=self.R, query=f'?anchorId={self.A}'), True)
        self.assertIs(self.check('/api/browse/{snapshot}/impact-anchor/{requirement}', requirement='REQ-FIFO-001', query=f'?anchorId={self.A}'), False)

    def test_impact_step(self):
        route = '/api/browse/{snapshot}/impact-step/{requirement}'
        result = self.check(route, requirement=self.R, query='?direction=1')
        self.assertIsNotNone(result)
        self.assertEqual(result['anchor']['kind'], 'Anchor')
        self.assertEqual(result['offset'] % browse.IMPACT_PAGE, 0)
        status, _ = self.get(f'/api/browse/{self.model.snapshot_id}/impact-step/{self.R}?direction=0')
        self.assertEqual(status, 400)
        status, _ = self.get(f'/api/browse/{self.model.snapshot_id}/impact-step/{self.R}?direction=1&anchor=UNKNOWN')
        self.assertEqual(status, 404)

    def test_verification_and_anchor_page(self):
        body = self.check('/api/browse/{snapshot}/verification/{requirement}', requirement=self.R)
        self.assertTrue(body['active'])
        self.assertTrue(all(item['kind'] == 'Anchor' for item in body['active']))
        page = None
        for line in range(1, 80):
            candidate = self.check('/api/browse/{snapshot}/anchor-page', query=f'?artifact=ART-RTL&line={line}&start=0')
            if candidate['total']:
                page = candidate
                break
        self.assertIsNotNone(page, 'no ART-RTL line is covered by an anchor')
        self.assertTrue(page['items'])
        self.assertTrue(all(isinstance(item, str) and item.startswith('ANC-') for item in page['items']), page)

    def test_unknown_snapshot_is_409(self):
        status, _ = self.get('/api/browse/' + '0' * 64 + f'/impact/{self.R}')
        self.assertEqual(status, 409)

    def test_schemas_reject_wrong_shapes(self):
        self.assertFalse(validator('/api/browse/{snapshot}/impact-anchor/{requirement}', 200).is_valid('yes'))
        self.assertFalse(validator('/api/browse/{snapshot}/impact/{requirement}', 200).is_valid({'targets': [{'anchor': {}}], 'targetCount': 1, 'offset': 0}))
        self.assertFalse(validator('/api/browse/{snapshot}/anchor/{anchor}', 200).is_valid({'id': 'A'}))


if __name__ == '__main__':
    unittest.main()
