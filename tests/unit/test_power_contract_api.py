"""#353: snapshot-pinned power contract view API (docs/47 9.4). Not acceptance without independent review."""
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

PATH = '/api/v1/power-contract/view'
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
P = 'prof'


def contract(snapshot, profile=P, **extra):
    base = {'snapshotId': snapshot, 'profileId': profile,
            'domains': [{'id': 'D1', 'name': 'CORE', 'states': [
                {'id': 'ST1', 'supplyStatus': 'off', 'clockPolicy': 'stopped', 'resetPolicy': 'asserted'},
                {'id': 'ST2', 'supplyStatus': 'on'}]}],
            'steps': [{'id': 'B', 'domain': 'D1', 'action': 'power_off', 'after': ['A']},
                      {'id': 'A', 'domain': 'D1', 'action': 'isolate'}]}
    base.update(extra)
    return base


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
        cls.model.__dict__.pop('power_contract_cases', None)

    def setUp(self):
        self.model.__dict__.pop('power_contract_cases', None)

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

    def test_view_is_built_by_core_without_filling_unknown(self):
        sid = self.model.snapshot_id
        self.model.power_contract_cases = [dict(id='PWR-1', contract=contract(sid))]
        status, body = self.get(snapshot=sid)
        view = body['data']['items'][0]['view']
        self.assertEqual((status, body['data']['status'], view['snapshotId']), (200, 'available', sid))
        self.assertEqual([r['id'] for r in view['sequence']], ['A', 'B'])
        self.assertEqual(view['states'][1]['clockPolicy'], 'unknown')

    def test_cycle_has_no_confirmed_order(self):
        sid = self.model.snapshot_id
        steps = [{'id': 'A', 'domain': 'D1', 'action': 'x', 'after': ['B']},
                 {'id': 'B', 'domain': 'D1', 'action': 'y', 'after': ['A']}]
        self.model.power_contract_cases = [dict(id='PWR-1', contract=contract(sid, steps=steps))]
        view = self.get(snapshot=sid)[1]['data']['items'][0]['view']
        self.assertEqual({r['orderStatus'] for r in view['sequence']}, {'cycle'})

    def test_stale_evidence_is_marked_stale(self):
        sid = self.model.snapshot_id
        ev = [{'id': 'E1', 'snapshotId': sid, 'profileId': P}, {'id': 'E2', 'snapshotId': '0' * 64, 'profileId': P}]
        self.model.power_contract_cases = [dict(id='PWR-1', contract=contract(sid, evidence=ev))]
        view = self.get(snapshot=sid)[1]['data']['items'][0]['view']
        self.assertEqual([e['status'] for e in view['evidence']], ['current', 'stale'])

    def test_snapshot_mismatch_in_data_is_unknown(self):
        self.model.power_contract_cases = [dict(id='PWR-1', contract=contract('0' * 64))]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))
        self.assertIn('mismatch', body['data']['reason'])

    def test_profile_mismatch_in_data_is_unknown(self):
        sid = self.model.snapshot_id
        self.model.power_contract_cases = [dict(id='PWR-1', contract=contract(sid), profile='other')]
        status, body = self.get(snapshot=sid)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))

    def test_malformed_case_is_unknown(self):
        sid = self.model.snapshot_id
        self.model.power_contract_cases = [dict(id='PWR-1', contract=contract(sid, steps=[{'domain': 'D1'}]))]
        status, body = self.get(snapshot=sid)
        self.assertEqual((status, body['data']['status']), (200, 'unknown'))

    def test_old_snapshot_and_bad_queries(self):
        self.assertEqual(self.get(snapshot='0' * 64)[0], 409)
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(snapshot=self.model.snapshot_id, profile='x')[0], 400)

    def test_openapi_defines_the_path(self):
        schema = API['paths'][PATH]['get']['responses']['200']['content']['application/json']['schema']
        self.assertEqual(schema['properties']['data']['properties']['status']['enum'], ['available', 'unknown'])


if __name__ == '__main__':
    unittest.main()
