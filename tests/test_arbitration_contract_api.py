"""#333 docs/43 9.4: version-pinned read API for the arbitration contract view (real HTTP GET, real project)."""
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
PATH = '/api/v1/arbitration-contract'


def validator(status='200'):
    schema = API['paths'][PATH]['get']['responses'][status]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class ArbitrationContractApi(unittest.TestCase):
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
        cls.spec = next(r['id'] for r in cls.model.records.values()
                        if r['kind'] == 'Artifact' and r.get('artifactKind') == 'spec')

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def get(self, **extra):
        query = urlencode(dict(self.q, **extra))
        try:
            with urlopen(Request(self.base + PATH + '?' + query,
                                 headers={'X-SAEL-Session': self.state.token}), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def test_contract_table_timeline_and_unknowns(self):
        events = json.dumps([{'cycle': 1, 'kind': 'grant_present', 'requester': 1},
                             {'cycle': 2, 'kind': 'accept', 'requester': 1},
                             {'cycle': 5, 'kind': 'complete', 'requester': 1}])
        status, body = self.get(artifact=self.spec, requests='11', state='IDLE', events=events)
        self.assertEqual(status, 200)
        validator().validate(body)
        data = body['data']
        self.assertEqual(data['contract']['pointerUpdate']['formula'], 'pointerPost = (owner + 1) mod N')
        self.assertEqual(data['requesterTable']['selected'], 'unknown')
        self.assertEqual(data['fairnessJudgment']['status'], 'unknown')
        self.assertIn('lock rule', data['contract']['unknowns'])
        self.assertEqual([e['pointerPost'] for e in data['timeline']['events']], [0, 0, 0])
        self.assertEqual(data['timeline']['status'], 'current')

    def test_unknown_state_does_not_become_ineligible(self):
        status, body = self.get(artifact=self.spec, requests='10')
        self.assertEqual(status, 200)
        table = body['data']['requesterTable']
        self.assertEqual([r['eligible'] for r in table['rows']], [None, False])
        self.assertEqual(table['selected'], 'unknown')

    def test_error_cases(self):
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(artifact=self.spec, requests='1x')[0], 400)
        self.assertEqual(self.get(artifact=self.spec, requests='111')[0], 400)
        self.assertEqual(self.get(artifact=self.spec, events='not json')[0], 400)
        self.assertEqual(self.get(artifact=self.spec, events='{"a":1}')[0], 400)
        self.assertEqual(self.get(artifact='ART-NONE')[0], 404)
        status, error = self.get(artifact='ART-NONE')
        validator('404').validate(error)

    def test_snapshot_and_profile_mismatch_conflict(self):
        for key, value in (('snapshot', '0' * 64), ('profile', 'other')):
            query = urlencode(dict(self.q, artifact=self.spec, **{key: value}))
            with self.assertRaises(HTTPError) as ctx:
                urlopen(Request(self.base + PATH + '?' + query, headers={'X-SAEL-Session': self.state.token}))
            self.assertEqual(ctx.exception.code, 409)
            ctx.exception.close()


if __name__ == '__main__':
    unittest.main()
