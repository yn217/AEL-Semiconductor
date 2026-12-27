"""#373: snapshot-pinned transaction ordering view API (docs/51 9.4). Not acceptance without independent review."""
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

PATH = '/api/v1/transaction-ordering/view'
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
P = 'prof'
EVENTS = [{'seq': 1, 'kind': 'accept', 'id': 'A'}, {'seq': 2, 'kind': 'accept', 'id': 'B'},
          {'seq': 3, 'kind': 'complete', 'id': 'B'}]


def contract(snapshot, profile=P, **extra):
    base = {'snapshot': snapshot, 'profile': profile, 'orderingRules': [], 'resetRule': 'flush'}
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
        cls.model.__dict__.pop('transaction_ordering_cases', None)

    def setUp(self):
        self.model.__dict__.pop('transaction_ordering_cases', None)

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

    def test_response_carries_current_profile_for_staleness_check(self):
        _, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(body['profileId'], self.model.profile)

    def test_result_is_built_by_core_and_unstated_rules_stay_unknown(self):
        sid = self.model.snapshot_id
        report = [{'id': 'B', 'kind': 'different-id-order-violation'}]
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract(sid), events=EVENTS, report=report)]
        status, body = self.get(snapshot=sid)
        item = body['data']['items'][0]
        self.assertEqual((status, body['data']['status'], item['result']['snapshot'], item['profile']), (200, 'available', sid, P))
        self.assertEqual(item['result']['outstandingSet'], ['A#0.1'])
        self.assertEqual(list(item['result']['timeline']), ['A', 'B'])
        self.assertIn('unknown', {f['kind'] for f in item['result']['findings']})
        self.assertEqual(item['comparison']['state'], 'compared')
        self.assertEqual(item['comparison']['reportOnly'], report)

    def test_response_carries_ordering_rules_for_display(self):
        sid = self.model.snapshot_id
        rules = [{'scope': 'same-id', 'relation': 'in-order', 'exceptions': []}]
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract(sid, orderingRules=rules), events=EVENTS)]
        item = self.get(snapshot=sid)[1]['data']['items'][0]
        self.assertEqual(item['orderingRules'], rules)

    def test_retry_without_identity_rule_is_unknown_through_api(self):
        sid = self.model.snapshot_id
        events = [{'seq': 1, 'kind': 'accept', 'id': 'A'}, {'seq': 2, 'kind': 'accept', 'id': 'A', 'retry': True}]
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract(sid), events=events)]
        result = self.get(snapshot=sid)[1]['data']['items'][0]['result']
        self.assertEqual([t['acceptSequence'] for t in result['instances']], [1])
        self.assertIn('unknown', {f['kind'] for f in result['findings']})

    def test_limit_exceeded_is_reported(self):
        sid = self.model.snapshot_id
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract(sid, outstandingLimit=1), events=EVENTS)]
        findings = self.get(snapshot=sid)[1]['data']['items'][0]['result']['findings']
        self.assertIn('outstanding-exceeded', {f['kind'] for f in findings})

    def test_snapshot_mismatch_in_data_is_unknown(self):
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract('0' * 64), events=EVENTS)]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))
        self.assertIn('mismatch', body['data']['reason'])

    def test_profile_mismatch_in_data_is_unknown(self):
        sid = self.model.snapshot_id
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract(sid), events=EVENTS, profile='other')]
        status, body = self.get(snapshot=sid)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))

    def test_malformed_case_is_unknown(self):
        sid = self.model.snapshot_id
        self.model.transaction_ordering_cases = [dict(id='TO-1', contract=contract(sid), events=[{'seq': 1}, 3])]
        status, body = self.get(snapshot=sid)
        self.assertEqual((status, body['data']['status'], body['data']['items']), (200, 'unknown', []))

    def test_old_snapshot_and_bad_queries(self):
        self.assertEqual(self.get(snapshot='0' * 64)[0], 409)
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(snapshot=self.model.snapshot_id, profile='x')[0], 400)

    def test_openapi_defines_the_path(self):
        schema = API['paths'][PATH]['get']['responses']['200']['content']['application/json']['schema']
        self.assertEqual(schema['properties']['data']['properties']['status']['enum'], ['available', 'unknown'])


if __name__ == '__main__':
    unittest.main()
