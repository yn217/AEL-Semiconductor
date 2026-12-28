"""#434 docs/64 9.3: version-pinned read API for reference model independence/staleness (real HTTP GET)."""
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
import reference_scoreboard as sb
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
PATH = '/api/v1/reference-scoreboard'


def validator(status='200'):
    schema = API['paths'][PATH]['get']['responses'][status]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class ReferenceScoreboardApi(unittest.TestCase):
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

    def get(self, **parts):
        params = dict(self.q)
        for k, v in parts.items():
            params[k] = v if isinstance(v, str) else json.dumps(v)
        try:
            with urlopen(Request(self.base + PATH + '?' + urlencode(params),
                                 headers={'X-SAEL-Session': self.state.token}), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def data(self, **parts):
        status, body = self.get(**parts)
        self.assertEqual(status, 200, body)
        validator().validate(body)
        return body['data']

    def ev(self, i, digest='v1', **kw):
        base = dict(id=i, status='pass', snapshotId=self.q['snapshot'], profileId=self.q['profile'], modelVersionDigest=digest)
        base.update(kw)
        return base

    def test_independence_risk_is_shown_and_never_confirmed(self):
        d = self.data(model=dict(versionDigest='v1', sharedImplementationDigests=['h1'], derivedFromDut=False,
                                 rtlDependencies=[]), rtlDigests=['h1'])
        self.assertEqual(d['independence']['status'], 'risk')
        self.assertFalse(d['independence']['independentOracle'])
        d = self.data(model=dict(versionDigest='v1', sharedImplementationDigests=[], derivedFromDut=True, rtlDependencies=['a.sv']))
        self.assertEqual(len(d['independence']['reasons']), 2)

    def test_unrecorded_independence_is_unknown(self):
        self.assertEqual(self.data(model={'versionDigest': 'v1'})['independence']['status'], 'unknown')
        full = dict(versionDigest='v1', sharedImplementationDigests=[], derivedFromDut=False, rtlDependencies=[])
        d = self.data(model=full)['independence']
        self.assertEqual((d['status'], d['independentOracle']), ('no_recorded_dependency', False))

    def test_model_version_change_marks_old_evidence_stale_and_keeps_it(self):
        d = self.data(model={'versionDigest': 'v2'}, evidence=[self.ev('E1', 'v1'), self.ev('E2', 'v2'), self.ev('E3', None)])
        got = {e['id']: e for e in d['evidence']}
        self.assertEqual((got['E1']['state'], got['E1']['kept']), ('stale', True))
        self.assertEqual(got['E2']['state'], 'current')
        self.assertEqual(got['E3']['state'], 'unknown')
        self.assertEqual(len(d['evidence']), 3)

    def test_other_snapshot_profile_notrun_and_demo_are_excluded(self):
        evidence = [self.ev('A', snapshotId='other'), self.ev('B', profileId='other'), self.ev('C', demo=True),
                    self.ev('D', status='not_run'), dict(id='E')]
        d = self.data(model={'versionDigest': 'v1'}, evidence=evidence)
        self.assertEqual([e['state'] for e in d['evidence']], ['excluded'] * 5)
        self.assertEqual((d['snapshotId'], d['profileId']), (self.q['snapshot'], self.q['profile']))

    def test_runner_gate(self):
        m = {'versionDigest': 'v1'}
        for runner, allowed in ((None, False), ({'permitted': True, 'phase': 'mvp'}, False),
                                ({'permitted': False, 'phase': 'later'}, False), ({'permitted': True, 'phase': 'later'}, True)):
            self.assertEqual(self.data(model=m, runner=runner)['runner']['allowed'], allowed, runner)

    def test_bad_requests(self):
        cases = [dict(), dict(model='{'), dict(model='[]'), dict(model={}, evidence='{}'), dict(model={}, rtlDigests='{}'),
                 dict(model={}, evidence=[dict(id='A'), dict(id='A')]), dict(model={}, evidence=[dict(status='pass')]),
                 dict(model={}, evidence='{')]
        for parts in cases:
            status, body = self.get(**parts)
            self.assertEqual(status, 400, parts)
            validator('400').validate(body)

    def test_pinned_version_conflict(self):
        status, _ = self.get(model={}, snapshot='stale-snapshot')
        self.assertEqual(status, 409)


class Links(unittest.TestCase):
    def test_bidirectional_links(self):
        fwd, back = sb.build_scoreboard_links(
            [dict(result='R1', spec_anchor='ANC-1', code_ref='model.py:3', evidence='EV-1'),
             dict(result='R2', spec_anchor='ANC-1', code_ref=None, evidence=None)], known_anchors={'ANC-1'})
        self.assertEqual(fwd['R1'], dict(spec_anchor='ANC-1', code_ref='model.py:3', evidence='EV-1'))
        self.assertEqual(back['ANC-1'], ['R1', 'R2'])
        self.assertEqual(back['EV-1'], ['R1'])

    def test_unresolved_or_malformed_rows_are_rejected(self):
        with self.assertRaises(ValueError):
            sb.build_scoreboard_links([dict(result='R', spec_anchor='X')], known_anchors={'ANC-1'})
        with self.assertRaises(ValueError):
            sb.build_scoreboard_links([dict(spec_anchor='ANC-1')])
        with self.assertRaises(ValueError):
            sb.build_scoreboard_links([dict(result='R'), dict(result='R')])

    def test_chain_links_resolve_in_both_directions(self):
        known = {'requirement': {'REQ-1'}, 'acceptance': {'ACC-1'}, 'obligation': set(),
                 'pattern': {'PAT-1'}, 'checkpoint': {'CHK-1'}}
        row = dict(result='R1', requirement='REQ-1', acceptance='ACC-1', pattern='PAT-1', checkpoint='CHK-1', evidence='EV-1')
        fwd, back = sb.build_scoreboard_links([row], known_chain=known)
        self.assertEqual(fwd['R1']['checkpoint'], 'CHK-1')
        self.assertEqual(back['REQ-1'], ['R1'])
        self.assertEqual(back['EV-1'], ['R1'])
        with self.assertRaises(ValueError):
            sb.build_scoreboard_links([dict(row, obligation='OBL-9')], known_chain=known)


class McpReferenceScoreboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from sael.integration import mcp
        model = SimpleNamespace(records={}, by_kind={'Trace': []}, profile='P1', snapshot_id='S1', config={'projectId': 'X'})
        cls.server = mcp.Server(model)

    def test_view_is_pinned_to_snapshot_and_profile_and_runs_nothing(self):
        out = self.server.call('reference_scoreboard_view', {'model': {'versionDigest': 'v1'}})
        self.assertEqual((out['snapshotId'], out['profileId']), ('S1', 'P1'))
        self.assertFalse(out['runner']['allowed'])

    def test_invalid_arguments_are_rejected(self):
        with self.assertRaises(ValueError):
            self.server.call('reference_scoreboard_view', {})
        with self.assertRaises(ValueError):
            self.server.call('reference_scoreboard_view', {'model': {}, 'evidence': 'not-a-list'})


if __name__ == '__main__':
    unittest.main()
