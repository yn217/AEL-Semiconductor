"""#115: real GET responses of source-inventory, verification-plan, plan-assessment, partition-drafts and
partition-frontier satisfy the schemas documented in api/openapi.json (including the paged and the empty cases)."""
import json
import shutil
import sys
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path, status='200'):
    schema = API['paths'][path]['get']['responses'][status]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class ApiReadGetResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = Path(cls.tmp.name) / 'project'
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
        cls.q = dict(snapshot=cls.model.snapshot_id, profile=cls.model.profile)
        cls.target = dict(requirement='REQ-FIFO-001', acceptance='AC-01', viewpoint='FUNC')
        cls.ctx = dict(snapshotId=cls.model.snapshot_id, requirementId='REQ-FIFO-001', acceptanceId='AC-01', viewpoint='FUNC')

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def call(self, method, path, body=None):
        headers = {'X-SAEL-Session': self.state.token}
        if method == 'POST':
            headers.update({'Content-Type': 'application/json', 'Origin': self.base, 'X-SAEL-Confirm': 'yes'})
        try:
            with urlopen(Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=headers, method=method), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, route, **extra):
        status, body = self.call('GET', f'/api/v1/{route}?' + urlencode(dict(self.q, **extra)))
        return status, body

    def test_source_inventory_pages_and_filters(self):
        status, first = self.get('source-inventory', artifact='ART-SPEC', limit=50)
        self.assertEqual(status, 200, first)
        validator('/api/v1/source-inventory').validate(first)
        self.assertEqual((first['data']['unitCount'], len(first['data']['units'])), (160, 50))
        self.assertTrue(first['nextCursor'])
        status, second = self.get('source-inventory', artifact='ART-SPEC', limit=50, cursor=first['nextCursor'])
        validator('/api/v1/source-inventory').validate(second)
        self.assertTrue({u['id'] for u in first['data']['units']}.isdisjoint(u['id'] for u in second['data']['units']))
        status, partial = self.get('source-inventory', artifact='ART-SPEC', disposition='partial', limit=500)
        validator('/api/v1/source-inventory').validate(partial)
        self.assertEqual({u['disposition'] for u in partial['data']['units']}, {'partial'})
        self.assertFalse(first['data']['complete'])
        self.assertEqual(self.get('source-inventory')[0], 400)                                    # artifact is required
        self.assertEqual(self.get('source-inventory', artifact='ART-SPEC', disposition='bogus')[0], 400)
        status, error = self.get('source-inventory', artifact='ART-RTL')
        self.assertEqual(status, 422, error)                                                       # not a specification
        validator('/api/v1/source-inventory', '422').validate(error)

    def test_verification_plan(self):
        status, body = self.get('verification-plan', limit=2)
        self.assertEqual(status, 200, body)
        validator('/api/v1/verification-plan').validate(body)
        self.assertEqual(len(body['data']['rows']), 2)
        self.assertEqual(body['data']['assessmentCounts']['not_assessed'] + sum(
            n for k, n in body['data']['assessmentCounts'].items() if k != 'not_assessed'), body['data']['denominator'])

    def test_plan_assessment_empty_then_draft(self):
        status, empty = self.get('plan-assessment', **self.target)
        self.assertEqual((status, empty['data']['revision'], empty['data']['assessment']), (200, 0, None))
        validator('/api/v1/plan-assessment').validate(empty)
        self.assertEqual(self.call('POST', '/api/v1/plan-assessment', dict(self.ctx, revision=0, action='draft',
            decision='applicable', reason='r', actor='a', sourceAnchorRefs=['ANC-SPEC-001']))[0], 200)
        status, full = self.get('plan-assessment', **self.target)
        validator('/api/v1/plan-assessment').validate(full)
        self.assertEqual((full['data']['revision'], full['data']['assessment']['status']), (1, 'draft'))
        self.assertEqual(self.get('plan-assessment', requirement='REQ-FIFO-001')[0], 400)

    def test_partition_drafts_and_frontier(self):
        status, none = self.get('partition-drafts', **self.target)
        validator('/api/v1/partition-drafts').validate(none)
        self.assertEqual(none['data']['drafts'], [])
        prop = dict(self.ctx, sourceAnchorRefs=['ANC-SPEC-001'], axis='depth', lower='0', upper='16',
                    comparisons=[{'operator': '>=', 'constant': '8'}], boundaries=['15'])
        digest = self.call('POST', '/api/v1/integer-partition-preview', prop)[1]['data']['scopeDigest']
        self.call('POST', '/api/v1/partition-drafts', {'proposal': prop, 'scopeDigest': digest, 'actor': 'a', 'reason': 'r'})
        status, drafts = self.get('partition-drafts', **self.target)
        validator('/api/v1/partition-drafts').validate(drafts)
        self.assertEqual([d['status'] for d in drafts['data']['drafts']], ['draft'])
        self.call('POST', '/api/v1/partition-review', dict(self.ctx, scopeDigest=digest, decision='approved', actor='b', reason='ok'))
        scopes = dict(self.ctx, scopeDigests=[digest])
        scope = self.call('POST', '/api/v1/partition-frontier', dict(scopes, action='open', budget='4'))[1]['data']['scopeDigest']
        self.call('POST', '/api/v1/partition-frontier', dict(scopes, action='advance', budget='4', expectedNext='0', limit=3))
        status, page = self.get('partition-frontier', scope=scope, start='0', limit=2)
        self.assertEqual(status, 200, page)
        validator('/api/v1/partition-frontier').validate(page)
        self.assertEqual((page['data']['registered'], page['data']['next'], len(page['data']['rows'])), ('3', '2', 2))
        status, last = self.get('partition-frontier', scope=scope, start='2', limit=2)
        validator('/api/v1/partition-frontier').validate(last)
        self.assertEqual((last['data']['next'], len(last['data']['rows'])), (None, 1))
        status, error = self.get('partition-frontier', scope='0' * 64)
        self.assertEqual(status, 409, error)
        validator('/api/v1/partition-frontier', '409').validate(error)

    def test_schemas_reject_malformed_bodies(self):
        status, ok = self.get('source-inventory', artifact='ART-SPEC', limit=1)
        bad = json.loads(json.dumps(ok)); bad['data']['units'][0]['disposition'] = 'maybe'
        self.assertFalse(validator('/api/v1/source-inventory').is_valid(bad))
        bad = json.loads(json.dumps(ok)); del bad['data']['complete']
        self.assertFalse(validator('/api/v1/source-inventory').is_valid(bad))


if __name__ == '__main__':
    unittest.main()
