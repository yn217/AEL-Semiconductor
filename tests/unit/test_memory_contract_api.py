"""#328: snapshot-pinned memory contract comparison API and Core payload (docs/42 §9.4).

Unspecified rules stay unknown; no winner or read result is guessed."""
import json
import sys
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import memory_contract
import model_loader
import serve

PATH = '/api/v1/memory-contract/comparison'
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
MEM = dict(depth=8, width=8, ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='r0', kind='r', domainRef='clkA')])
ACCESSES = [dict(port='w0', op='write', address=3, data=0x34, domain='clkA'),
            dict(port='r0', op='read', address=3, domain='clkA')]


def payload(memory=MEM, observations=None, profile='P1', snapshot='S1'):
    return memory_contract.comparison_payload(memory, {3: 0x12}, ACCESSES, observations or {}, snapshot, profile)


class PayloadTest(unittest.TestCase):
    def test_unstated_same_address_rule_is_unknown_not_a_value(self):
        p = payload(observations={'rtl': dict(snapshot='S1', profile='P1', reads={'r0': 0x12}, post={3: 0x34})})
        self.assertEqual(p['reads'][0]['state'], 'unknown')
        self.assertIsNone(p['reads'][0]['value'])
        read_row = next(r for r in p['rows'] if r['kind'] == 'read')
        self.assertEqual(read_row['status'], 'unknown')
        self.assertEqual(p['notes'][0]['kind'], 'read_result_missing')
        self.assertTrue(p['portCombinations'])
        self.assertEqual(p['pre'], [dict(address=3, value=0x12)])

    def test_sourced_rule_gives_value_and_mismatch_is_reported(self):
        mem = dict(MEM, collisionRules=[dict(portPair=['r0', 'w0'], addressRelation='same_address',
                                             operationPair=['read', 'write'], timingRelation='same_cycle',
                                             maskRelation='not_applicable', readResult='old', sourceAnchors=['A-MEM'])])
        p = payload(mem, {'macro': dict(snapshot='S1', profile='P1', reads={'r0': 0x12}, post={3: 0x34}),
                          'rtl': dict(snapshot='S1', profile='P1', reads={'r0': 0x34}, post={3: 0x34})})
        self.assertEqual(p['reads'][0]['value'], 0x12)
        status = {(r['source'], r['kind']): r['status'] for r in p['rows']}
        self.assertEqual(status[('macro', 'read')], 'match')
        self.assertEqual(status[('rtl', 'read')], 'mismatch')

    def test_other_snapshot_or_profile_is_stale(self):
        mem = dict(MEM, collisionRules=[dict(portPair=['r0', 'w0'], addressRelation='same_address',
                                             operationPair=['read', 'write'], timingRelation='same_cycle',
                                             maskRelation='not_applicable', readResult='old', sourceAnchors=['A-MEM'])])
        p = payload(mem, {'rtl': dict(snapshot='S0', profile='P1', reads={'r0': 0x12}, post={3: 0x34})})
        self.assertEqual({r['status'] for r in p['rows']}, {'stale'})

    def test_invalid_memory_is_rejected(self):
        with self.assertRaises(ValueError):
            payload(dict(MEM, depth=0))

    def test_payload_is_json_serialisable(self):
        json.dumps(payload())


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
        cls.model.__dict__.pop('memory_contract_cases', None)

    def get(self, **params):
        request = Request(self.base + PATH + '?' + urlencode(params), headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def setUp(self):
        self.model.__dict__.pop('memory_contract_cases', None)
        # These HTTP tests isolate Core rendering; project review loading is
        # tested separately through the real adapter.
        loader = patch('sael.source.memory_comparison_cases.project_memory_cases',
                       side_effect=lambda model: getattr(model, 'memory_contract_cases', []))
        loader.start()
        self.addCleanup(loader.stop)

    def test_without_reviewed_data_status_is_unknown_with_no_items(self):
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(status, 200)
        self.assertEqual(body['snapshotId'], self.model.snapshot_id)
        self.assertEqual((body['data']['status'], body['data']['items'], body['data']['total']), ('unknown', [], 0))

    def test_cases_are_judged_by_core(self):
        self.model.memory_contract_cases = [dict(memory=MEM, pre={3: 0x12}, accesses=ACCESSES, profile='P1')]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(status, 200)
        data = body['data']
        self.assertEqual((data['status'], data['total']), ('available', 1))
        self.assertEqual(data['items'][0]['snapshot'], self.model.snapshot_id)
        self.assertEqual(data['items'][0]['reads'][0]['state'], 'unknown')

    def test_bank_arbitration_reaches_comparison_api(self):
        policy = dict(snapshotId=self.model.snapshot_id, profileId='P1', capacityPerBank=1,
                      priority=['r0', 'w0'], sourceAnchors=['BANK-RULE'])
        self.model.memory_contract_cases = [dict(memory=dict(MEM, bankCount=1), pre={3: 0x12},
            accesses=ACCESSES, profile='P1', bankPolicy=policy)]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(status, 200)
        item = body['data']['items'][0]
        self.assertEqual([r['status'] for r in item['bankArbitration']['requests']], ['rejected', 'accepted'])
        self.assertEqual(item['post'][0]['value'], 0x12)
        self.assertIn('BANK-RULE', item['anchorRefs'])

    def test_read_timing_reaches_comparison_api(self):
        self.model.memory_contract_cases = [dict(memory=dict(MEM, ports=[dict(MEM['ports'][1], readLatency=2)]),
            pre={3: 0x12}, accesses=[dict(port='r0', op='read', address=3, acceptCycle=4, consumeCycle=7)],
            profile='P1', observations=dict(rtl=dict(snapshot=self.model.snapshot_id, profile='P1',
                reads={'r0': 0x12}, readTiming={'r0': dict(acceptCycle=4, presentCycle=5, consumeCycle=7)})))]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(status, 200)
        self.assertEqual([r['status'] for r in body['data']['items'][0]['timingRows']], ['match', 'mismatch', 'match'])

    def test_lifecycle_reaches_comparison_api(self):
        lifecycle = dict(snapshotId=self.model.snapshot_id, profileId='P1', event='reset',
                         reset=dict(kind='constant', value=0), accessOrder='suppress', sourceAnchors=['RESET'])
        self.model.memory_contract_cases = [dict(memory=MEM, pre={3: 0x12}, accesses=ACCESSES,
                                                 profile='P1', lifecycle=lifecycle)]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(status, 200)
        item = body['data']['items'][0]
        self.assertEqual(item['lifecycleEvidence']['rule'], 'constant')
        self.assertEqual(item['post'][0]['value'], 0)
        self.assertEqual(item['reads'], [])

    def test_invalid_case_data_is_unknown_not_an_error_value(self):
        self.model.memory_contract_cases = [dict(memory=dict(MEM, depth=0), accesses=[])]
        status, body = self.get(snapshot=self.model.snapshot_id)
        self.assertEqual(status, 200)
        self.assertEqual((body['data']['status'], body['data']['items']), ('unknown', []))

    def test_old_snapshot_is_a_conflict_and_bad_queries_are_rejected(self):
        self.assertEqual(self.get(snapshot='0' * 64)[0], 409)
        self.assertEqual(self.get()[0], 400)
        self.assertEqual(self.get(snapshot=self.model.snapshot_id, profile='x')[0], 400)

    def test_openapi_defines_the_path_with_unknown_status(self):
        schema = API['paths'][PATH]['get']['responses']['200']['content']['application/json']['schema']
        self.assertEqual(schema['properties']['data']['properties']['status']['enum'], ['available', 'unknown'])


if __name__ == '__main__':
    unittest.main()
