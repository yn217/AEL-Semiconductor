"""#115: the seven partition / plan-assessment POST routes behave as documented in api/openapi.json.

A real-HTTP walk through the whole M2 flow (assessment -> preview -> draft -> review -> explore -> frontier -> target
assessment). Every success body must satisfy its documented schema, every valid request must satisfy the documented
request schema, and a request with an unknown extra field must be refused by the server AND rejected by the schema."""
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
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
P = '/api/v1/'


def check(path, kind):
    op = API['paths'][path]['post']
    schema = op['requestBody']['content']['application/json']['schema'] if kind == 'request' else \
        op['responses']['200']['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class PartitionRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = Path(cls.tmp.name) / 'project'
        shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        cls.model = cls.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = project, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
        snap = cls.model.snapshot_id
        cls.ctx = dict(snapshotId=snap, requirementId='REQ-FIFO-001', acceptanceId='AC-01', viewpoint='FUNC')
        cls.refs = ['ANC-SPEC-001']
        cls.results = {}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.tmp.cleanup()

    def post(self, route, body):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                   'Origin': self.base, 'X-SAEL-Confirm': 'yes'}
        try:
            with urlopen(Request(self.base + P + route, data=json.dumps(body).encode(), headers=headers,
                                 method='POST'), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def ok(self, route, body):
        """POST a valid request and validate both directions against the documented schemas."""
        path = P + route
        check(path, 'request').validate(body)
        status, response = self.post(route, body)
        self.assertEqual(status, 200, response)
        check(path, 'response').validate(response)
        return response

    def refused(self, route, body, *codes):
        status, response = self.post(route, body)
        self.assertIn(status, codes or (400, 409, 422), response)
        self.assertEqual(response['code'], f'HTTP_{status}')

    def test_01_plan_assessment_draft_then_independent_review(self):
        draft = self.ok('plan-assessment', dict(self.ctx, revision=0, action='draft', decision='applicable',
                                                reason='needed', actor='alice', sourceAnchorRefs=self.refs))
        self.assertEqual((draft['status'], draft['revision']), ('draft', 1))
        self.refused('plan-assessment', dict(self.ctx, revision=1, action='review', decision='approved',
                                             reason='self', actor='ALICE'), 422)           # same person cannot review
        self.refused('plan-assessment', dict(self.ctx, revision=0, action='review', decision='approved',
                                             reason='stale', actor='bob'), 409)             # stale revision
        reviewed = self.ok('plan-assessment', dict(self.ctx, revision=1, action='review', decision='approved',
                                                   reason='ok', actor='bob'))
        self.assertEqual((reviewed['status'], reviewed['reviewer']), ('approved', 'bob'))

    def test_02_partition_flow(self):
        prop = dict(self.ctx, sourceAnchorRefs=self.refs, axis='depth', lower='0', upper='16',
                    comparisons=[{'operator': '>=', 'constant': '8'}], boundaries=['15'])
        preview = self.ok('integer-partition-preview', prop)['data']
        self.assertEqual([p['lower'] for p in preview['partitions']], ['0', '1', '2', '8', '15', '16'])
        digest = preview['scopeDigest']
        saved = self.ok('partition-drafts', {'proposal': prop, 'scopeDigest': digest, 'actor': 'alice', 'reason': 'r'})
        self.assertEqual(saved['data']['status'], 'draft')
        self.refused('partition-review', dict(self.ctx, scopeDigest=digest, decision='approved', actor='alice', reason='x'), 422)
        reviewed = self.ok('partition-review', dict(self.ctx, scopeDigest=digest, decision='approved', actor='bob', reason='ok'))
        self.assertEqual(reviewed['data']['status'], 'approved')
        self.refused('partition-review', dict(self.ctx, scopeDigest=digest, decision='rejected', actor='carol', reason='x'), 409)
        explore = self.ok('partition-explore', dict(self.ctx, scopeDigests=[digest], start='0', limit=3))
        self.assertEqual((explore['data']['total'], explore['data']['next']), ('6', '3'))
        self.assertEqual(len(explore['data']['rows']), 3)
        self.__class__.results['digest'] = digest

    def test_02b_256_digit_bounds_and_padded_actor(self):
        prop = dict(self.ctx, sourceAnchorRefs=self.refs, axis='wide', lower='0', upper='9' * 256,
                    comparisons=[], boundaries=[])
        data = self.ok('integer-partition-preview', prop)['data']
        self.assertEqual(len(data['domainSize']), 257)         # 10**256 needs 257 digits
        wide = dict(prop, lower='-' + '9' * 256)
        self.assertEqual(len(self.ok('integer-partition-preview', wide)['data']['domainSize']), 257)
        padded = {'proposal': prop, 'scopeDigest': data['scopeDigest'], 'actor': 'a' * 100 + ' ', 'reason': 'r'}
        self.ok('partition-drafts', padded)                      # the server strips before measuring

    def test_03_frontier_and_target_assessment(self):
        digest = self.results['digest']
        scopes = dict(self.ctx, scopeDigests=[digest])
        opened = self.ok('partition-frontier', dict(scopes, action='open', budget='4'))['data']
        self.assertEqual((opened['next'], opened['state']), ('0', 'partial'))
        advanced = self.ok('partition-frontier', dict(scopes, action='advance', expectedNext='0', limit=2, budget='4'))['data']
        self.assertEqual((advanced['next'], advanced['counts']['queued']), ('2', 2))
        self.refused('partition-frontier', dict(scopes, action='advance', expectedNext='0', limit=1, budget='4'), 409)
        scope = advanced['scopeDigest']
        base = dict(snapshotId=self.ctx['snapshotId'], scopeDigest=scope)
        proposed = self.ok('partition-target-assessment', dict(base, ordinal='0', revision=0, action='propose', actor='alice',
                           reason='r', expected='accept when depth is low', sourceAnchorRefs=self.refs))['data']
        self.assertEqual((proposed['state'], proposed['revision']), ('proposed', 1))
        approved = self.ok('partition-target-assessment', dict(base, ordinal='0', revision=1, action='review',
                           decision='approved', actor='bob', reason='ok'))['data']
        self.assertEqual((approved['state'], approved['reviewer']), ('approved', 'bob'))
        needs = self.ok('partition-target-assessment', dict(base, ordinal='1', revision=0, action='needs_input',
                        actor='alice', reason='unclear'))['data']
        self.assertEqual(needs['state'], 'needs_input')
        self.refused('partition-target-assessment', dict(base, ordinal='3', revision=0, action='needs_input',
                     actor='alice', reason='x'), 409)                                       # not registered yet
        again = self.ok('partition-frontier', dict(scopes, action='open', budget='4'))['data']
        self.assertEqual((again['next'], again['counts']['approved'], again['counts']['needs_input']), ('2', 1, 1))

    def test_04_unknown_fields_are_refused_by_server_and_schema(self):
        digest = self.results.get('digest') or '0' * 64
        cases = {
            'plan-assessment': dict(self.ctx, revision=0, action='draft', decision='applicable', reason='r',
                                    actor='a', sourceAnchorRefs=self.refs),
            'integer-partition-preview': dict(self.ctx, sourceAnchorRefs=self.refs, axis='d', lower='0', upper='1',
                                              comparisons=[], boundaries=[]),
            'partition-drafts': {'proposal': dict(self.ctx), 'scopeDigest': digest, 'actor': 'a', 'reason': 'r'},
            'partition-review': dict(self.ctx, scopeDigest=digest, decision='approved', actor='a', reason='r'),
            'partition-explore': dict(self.ctx, scopeDigests=[digest], start='0', limit=1),
            'partition-frontier': dict(self.ctx, scopeDigests=[digest], action='open', budget='1'),
            'partition-target-assessment': dict(snapshotId=self.ctx['snapshotId'], scopeDigest=digest, ordinal='0',
                                                revision=0, action='needs_input', actor='a', reason='r'),
        }
        for route, body in cases.items():
            with self.subTest(route=route):
                bad = dict(body, unexpected=1)
                self.assertFalse(check(P + route, 'request').is_valid(bad))
                self.refused(route, bad, 400, 422, 409)

    def test_05_schemas_reject_malformed_bodies(self):
        self.assertFalse(check(P + 'partition-explore', 'response').is_valid({'data': {'rows': []}}))
        self.assertFalse(check(P + 'plan-assessment', 'response').is_valid({'status': 'maybe'}))
        self.assertFalse(check(P + 'partition-frontier', 'request').is_valid(dict(self.ctx, scopeDigests=['x'],
                                                                                  action='open', budget='1')))
        self.assertFalse(check(P + 'integer-partition-preview', 'request').is_valid(
            dict(self.ctx, sourceAnchorRefs=[], axis='d', lower='0', upper='1', comparisons=[], boundaries=[])))


if __name__ == '__main__':
    unittest.main()
