"""#398 docs/56 9.4: version-pinned read API for the pattern verdict (real HTTP GET, real project)."""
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
PATH = '/api/v1/verification-pattern-detail'


def validator(status='200'):
    schema = API['paths'][PATH]['get']['responses'][status]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class PatternDetailApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = Path(cls.tmp.name) / 'project'
        shutil.copytree(ROOT / 'examples/axi_write_arbiter', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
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

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def get(self, checkpoints=None, **extra):
        params = dict(self.q, **extra)
        if checkpoints is not None:
            params['checkpoints'] = checkpoints if isinstance(checkpoints, str) else json.dumps(checkpoints)
        try:
            with urlopen(Request(self.base + PATH + '?' + urlencode(params),
                                 headers={'X-SAEL-Session': self.state.token}), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    @staticmethod
    def cp(i, result, fresh='current', **kw):
        return dict(id=i, required=True, result=result, freshness=fresh, **kw)

    def verdict(self, checkpoints, **extra):
        status, body = self.get(checkpoints, **extra)
        self.assertEqual(status, 200, body)
        validator().validate(body)
        return body['data']

    def test_status_rules_and_separate_result_freshness(self):
        self.assertEqual(self.verdict([self.cp('A', 'pass'), self.cp('B', 'pass')])['status'], 'pass')
        self.assertEqual(self.verdict([self.cp('A', 'pass'), self.cp('B', 'fail')])['status'], 'fail')
        self.assertEqual(self.verdict([self.cp('A', 'pass'), self.cp('B', 'not_run', 'none')])['status'], 'incomplete')
        self.assertEqual(self.verdict([self.cp('A', 'na', naApproved=True)])['status'], 'na')
        stale = self.verdict([self.cp('A', 'pass', 'stale')])
        self.assertEqual(stale['status'], 'incomplete')
        self.assertEqual((stale['checkpoints'][0]['result'], stale['checkpoints'][0]['freshness']), ('pass', 'stale'))

    def test_unjudgeable_cases_are_unknown_not_confirmed(self):
        self.assertEqual(self.verdict([])['status'], 'unknown')
        self.assertEqual(self.verdict([dict(id='A', result='pass', freshness='current')])['status'], 'unknown')
        self.assertEqual(self.verdict([self.cp('A', 'na', naApproved=True), self.cp('B', 'pass')])['status'], 'incomplete')
        self.assertEqual(self.verdict([self.cp('A', 'na')])['status'], 'incomplete')

    def test_other_snapshot_or_profile_evidence_is_not_counted(self):
        for key in ('snapshotId', 'profileId'):
            data = self.verdict([self.cp('A', 'pass', **{key: 'other'})])
            self.assertEqual(data['status'], 'incomplete')
            self.assertTrue(data['checkpoints'][0]['mismatch'])
            self.assertEqual(data['checkpoints'][0]['freshness'], 'none')
        data = self.verdict([self.cp('A', 'pass')])
        self.assertEqual((data['snapshotId'], data['profileId']), (self.q['snapshot'], self.q['profile']))

    def test_bad_requests(self):
        for bad in (None, '{', '{}', '[1]', [self.cp('A', 'pass'), self.cp('A', 'pass')],
                    [self.cp('A', 'maybe')], [self.cp('A', 'pass', 'old')], [dict(result='pass')]):
            status, body = self.get(bad)
            self.assertEqual(status, 400, bad)
            validator('400').validate(body)

    def test_pinned_version_conflict(self):
        status, _ = self.get([self.cp('A', 'pass')], snapshot='stale-snapshot')
        self.assertEqual(status, 409)
        status, _ = self.get([self.cp('A', 'pass')], profile='other-profile')
        self.assertIn(status, (400, 409))


if __name__ == '__main__':
    unittest.main()
