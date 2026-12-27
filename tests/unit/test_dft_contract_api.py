"""#363 docs/49 9.4: version-pinned read API for the DFT contract view (real HTTP GET, real project)."""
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
PATH = '/api/v1/dft-contract'


def validator(status='200'):
    schema = API['paths'][PATH]['get']['responses'][status]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class DftContractApi(unittest.TestCase):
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

    def contract(self, **over):
        c = dict(profile=self.q['profile'], snapshot=self.q['snapshot'],
                 modes=[dict(id='FUNC', kind='functional', entryConditions=['t=0']),
                        dict(id='SCAN', kind='test', entryConditions=['t=1'], clockRefs=['clk'], resetRules=['rst'],
                             exitConditions=['t=0'], scanEnableRule='se')],
                 chains=[dict(id='C1', modeRef='SCAN', orderedElementRefs=['a', 'b'], phases=['shift', 'capture'])],
                 memories=[dict(id='M1'), dict(id='M2')],
                 memoryTests=[dict(id='T1', memoryRef='M1', algorithmRef='A', startEvent='s', doneEvent='d', resultRule='r')])
        c.update(over)
        return c

    def get(self, contract=None, report=None, **extra):
        params = dict(self.q, **extra)
        if contract is not None:
            params['contract'] = contract if isinstance(contract, str) else json.dumps(contract)
        if report is not None:
            params['report'] = report if isinstance(report, str) else json.dumps(report)
        try:
            with urlopen(Request(self.base + PATH + '?' + urlencode(params),
                                 headers={'X-SAEL-Session': self.state.token}), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def test_unknown_unassigned_and_notrun_are_not_confirmed(self):
        status, body = self.get(self.contract())
        self.assertEqual(status, 200)
        validator().validate(body)
        data = body['data']
        func = data['modes']['rows'][0]
        self.assertEqual(func['clockRefs'], 'unknown')
        self.assertEqual(func['scanEnableRule'], 'unknown')
        self.assertIn('MODE_EXCLUSIVITY_UNKNOWN', [f['code'] for f in data['modes']['findings']])
        self.assertEqual({r['id']: r['status'] for r in data['memories']['rows']},
                         {'M1': 'assigned', 'M2': 'unassigned'})
        self.assertEqual(data['report']['rows'][0]['result'], 'notRun')

    def test_report_from_other_version_is_stale_not_current(self):
        report = dict(results=[dict(testRef='T1', result='pass', profile=self.q['profile'], snapshot='OLD')])
        status, body = self.get(self.contract(), report)
        self.assertEqual(status, 200)
        row = body['data']['report']['rows'][0]
        self.assertEqual((row['result'], row['reportedResult']), ('stale', 'pass'))
        report['results'][0]['snapshot'] = self.q['snapshot']
        self.assertEqual(self.get(self.contract(), report)[1]['data']['report']['rows'][0]['result'], 'pass')
        report['results'][0]['profile'] = 'other'
        self.assertEqual(self.get(self.contract(), report)[1]['data']['report']['rows'][0]['result'], 'stale')

    def test_applicability_and_execution_are_independent(self):
        report = dict(results=[dict(testRef='T1', result='outOfScope', **self.q)])
        status, body = self.get(self.contract(), report)
        self.assertEqual(status, 200)
        validator().validate(body)
        row = body['data']['report']['rows'][0]
        self.assertEqual((row['result'], row['applicability']), ('unknown', 'unknown'))
        self.assertIn('REPORT_EXCLUSION_UNSUPPORTED', [f['code'] for f in body['data']['report']['findings']])
        report['results'][0].update(outOfScopeReason='not a target', sourceAnchorRefs=['ANC-1'])
        row = self.get(self.contract(), report)[1]['data']['report']['rows'][0]
        self.assertEqual((row['result'], row['applicability'], row['execution']),
                         ('outOfScope', 'not_applicable', 'notRecorded'))
        report['results'][0]['result'] = 'fail'
        row = self.get(self.contract(), report)[1]['data']['report']['rows'][0]
        self.assertEqual((row['result'], row['execution']), ('fail', 'recorded'))
        report['results'][0]['result'] = 'notRun'
        row = self.get(self.contract(), report)[1]['data']['report']['rows'][0]
        self.assertEqual((row['result'], row['execution']), ('notRun', 'notRun'))

    def test_error_cases(self):
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get('not json')[0], 400)
        self.assertEqual(self.get('[1]')[0], 400)
        self.assertEqual(self.get(self.contract(), 'nope')[0], 400)
        self.assertEqual(self.get(self.contract(modes='x'))[0], 400)
        self.assertEqual(self.get(self.contract(), dict(results=[1]))[0], 400)
        validator('400').validate(self.get()[1])

    def test_contract_version_or_profile_mismatch_conflict(self):
        for key, value in (('snapshot', '0' * 64), ('profile', 'other')):
            status, error = self.get(self.contract(**{key: value}))
            self.assertEqual(status, 409)
            validator('409').validate(error)

    def test_request_snapshot_and_profile_mismatch_conflict(self):
        for key, value in (('snapshot', '0' * 64), ('profile', 'other')):
            status, _ = self.get(self.contract(), **{key: value})
            self.assertEqual(status, 409)


if __name__ == '__main__':
    unittest.main()
