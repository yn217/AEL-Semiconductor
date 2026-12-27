"""#313: snapshot-pinned read API for interface contract connections (docs/39 §7.4).

Unknown stays unknown: no reviewed contract data exists, so the API must never return a confirmed
direction or compatibility."""
import json
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from unittest.mock import patch
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

PATH = '/api/v1/interface-contract/connections'
API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


class InterfaceContractApiTest(unittest.TestCase):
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

    def get(self, **params):
        request = Request(self.base + PATH + '?' + urlencode(params), headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def query(self, module='fifo_system', **extra):
        return self.get(snapshot=self.model.snapshot_id, module=module, **extra)

    def edge(self, instance, module, **ports):
        return {'module': module, 'instance': instance, 'artifactId': 'A-' + module, 'resolution': 'resolved',
                'connectionMode': 'named', 'connectionCount': len(ports),
                'connections': [{'name': k, 'expression': v} for k, v in ports.items()],
                'parameterOverrides': []}

    def page(self):
        return {'module': 'top', 'status': 'available', 'artifactId': 'A-top', 'start': 0, 'total': 3,
                'items': [self.edge('u_a', 'ip_a', out='data', clk='clk'),
                          self.edge('u_b', 'ip_b', inp='data', clk='clk'),
                          self.edge('u_c', 'ip_a', out='data[3:0]')]}

    def test_normal_connections_are_structural_and_everything_else_unknown(self):
        with patch('hierarchy.children', return_value=self.page()):
            status, body = self.query(module='top')
        self.assertEqual(status, 200)
        self.assertEqual(body['snapshotId'], self.model.snapshot_id)
        data = body['data']
        self.assertEqual(data['status'], 'available')
        self.assertEqual(data['total'], len(data['items']))
        self.assertGreater(data['total'], 0)
        for item in data['items']:
            self.assertEqual(item['sides']['rtl'], 'available')
            self.assertEqual(item['sides']['spec'], 'unknown')
            self.assertEqual(item['sides']['sva'], 'unknown')
            self.assertEqual(item['direction'], 'unknown')
            self.assertEqual(item['compatibility'], 'unknown')
            self.assertGreaterEqual(len({e['instance'] for e in item['endpoints']}), 2)

    def test_items_follow_instantiation_order_of_the_hierarchy(self):
        with patch('hierarchy.children', return_value=self.page()):
            _, body = self.query(module='top')
        self.assertEqual([i['id'] for i in body['data']['items']], ['top:data', 'top:clk'])
        orders = [min(e['order'] for e in item['endpoints']) for item in body['data']['items']]
        self.assertEqual(orders, sorted(orders))

    def test_unregistered_module_returns_status_without_items(self):
        status, body = self.query(module='no_such_module')
        self.assertEqual(status, 200)
        self.assertEqual(body['data']['status'], 'missing')
        self.assertEqual(body['data']['items'], [])
        self.assertEqual(body['data']['total'], 0)

    def test_leaf_module_without_instances_has_no_connections(self):
        status, body = self.query(module='sync_fifo')
        self.assertEqual(status, 200)
        self.assertEqual(body['data']['items'], [])

    def test_old_snapshot_is_a_conflict(self):
        status, _ = self.get(snapshot='0' * 64, module='fifo_system')
        self.assertEqual(status, 409)

    def test_invalid_queries_are_rejected(self):
        self.assertEqual(self.get(module='fifo_system')[0], 400)
        self.assertEqual(self.get(snapshot=self.model.snapshot_id, module='1bad')[0], 400)
        self.assertEqual(self.query(start='x')[0], 400)
        self.assertEqual(self.query(size='1000')[0], 400)
        self.assertEqual(self.query(profile='other')[0], 400)

    def test_openapi_documents_unknown_only_judgments(self):
        schema = API['paths'][PATH]['get']['responses']['200']['content']['application/json']['schema']
        item = schema['properties']['data']['properties']['items']['items']['properties']
        self.assertEqual(item['direction']['enum'], ['unknown'])
        self.assertEqual(item['compatibility']['enum'], ['unknown'])


if __name__ == '__main__':
    unittest.main()
