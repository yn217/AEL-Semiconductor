"""#388: snapshot-pinned SoC consistency view API (docs/54 9.4). Not acceptance without independent review."""
import json
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

PATH = '/api/v1/soc-consistency/view'
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
ANCHORS = [{'instanceRef': 'u_a', 'role': 'rtl', 'anchorId': 'A1'}, {'instanceRef': 'u_b', 'role': 'spec', 'anchorId': 'B1'}]


def contract(width=16):
    return {'topRef': 'top', 'profileRef': 'P1',
            'ipBindings': [{'instanceRef': 'u_a', 'definitionRef': 'A', 'versionDigest': 'd1', 'profileRef': 'P1'},
                           {'instanceRef': 'u_b', 'definitionRef': 'B', 'versionDigest': 'd2', 'profileRef': 'P1'}],
            'connectionRefs': [{'id': 'c1', 'from': {'instanceRef': 'u_a', 'width': 32},
                                'to': {'instanceRef': 'u_b', 'width': width}, 'sourceAnchors': ANCHORS}]}


class ApiTest(unittest.TestCase):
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
        cls.model.__dict__.pop('soc_consistency_cases', None)

    def setUp(self):
        self.model.__dict__.pop('soc_consistency_cases', None)

    def get(self, **params):
        request = Request(self.base + PATH + '?' + urlencode(params), headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_without_reviewed_data_status_is_unknown(self):
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))

    def test_findings_are_judged_by_core_and_stamped_with_snapshot_profile(self):
        sid = self.model.snapshot_id
        self.model.soc_consistency_cases = [dict(id='SOC-1', contract=contract())]
        status, body = self.get(snapshot=sid)
        item = body['data']['items'][0]
        self.assertEqual((status, body['data']['status'], item['profile'], item['result']['verdict']), (200, 'available', 'P1', 'FAIL'))
        finding = next(f for f in item['result']['findings'] if f['ruleId'] == 'conn.width_mismatch')
        self.assertEqual((finding['snapshot'], finding['profile'], finding['classification']), (sid, 'P1', 'fail'))
        self.assertEqual(finding['sourceAnchors'], ANCHORS)

    def test_missing_evidence_stays_unknown_not_pass(self):
        self.model.soc_consistency_cases = [dict(id='SOC-1', contract=contract(width=32))]
        item = self.get(snapshot=self.model.snapshot_id)[1]['data']['items'][0]
        self.assertEqual(item['result']['verdict'], 'UNKNOWN')

    def test_ctx_snapshot_mismatch_is_unknown(self):
        self.model.soc_consistency_cases = [dict(id='SOC-1', contract=contract(), ctx={'snapshotId': '0' * 64})]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))
        self.assertIn('mismatch', body['data']['reason'])

    def test_profile_mismatch_is_unknown(self):
        self.model.soc_consistency_cases = [dict(id='SOC-1', contract=contract(), profile='other')]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))

    def test_malformed_case_is_unknown(self):
        self.model.soc_consistency_cases = [dict(id='SOC-1', contract=contract(), ctx=3)]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))

    def test_old_snapshot_and_bad_queries(self):
        self.assertEqual(self.get(snapshot='0' * 64)[0], 409)
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(snapshot=self.model.snapshot_id, profile='x')[0], 400)

    def test_openapi_defines_the_path(self):
        schema = API['paths'][PATH]['get']['responses']['200']['content']['application/json']['schema']
        self.assertEqual(schema['properties']['data']['properties']['status']['enum'], ['available', 'unknown'])

    def test_viewer_is_wired_to_the_api(self):
        src = (ROOT / 'viewer/components/hierarchy.js').read_text(encoding='utf8')
        self.assertIn('/api/v1/soc-consistency/view', src)
        self.assertIn('renderSocConsistency', src)


if __name__ == '__main__':
    unittest.main()
