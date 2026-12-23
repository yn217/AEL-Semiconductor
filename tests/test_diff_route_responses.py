"""#115: real responses of the Git diff routes must satisfy the documented schemas."""
import json
import sys
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))


def validator(path, status, method='get'):
    schema = API['paths'][path][method]['responses'][str(status)]['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class DiffRouteResponses(unittest.TestCase):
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

    def get(self, path):
        request = Request(self.base + path, headers={'X-SAEL-Session': self.state.token})
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def post(self, path, body, confirm=True):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                   'Origin': self.base}
        if confirm:
            headers['X-SAEL-Confirm'] = 'yes'
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method='POST')
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def page(self, path, query):
        status, body = self.get(f'{path}?snapshot={self.model.snapshot_id}&{query}&revision=HEAD')
        self.assertEqual(status, 200, body)
        validator(path, 200).validate(body)
        self.assertEqual(body['snapshotId'], self.model.snapshot_id)
        return body['data']

    def test_spec_section_diff_page(self):
        data = self.page('/api/v1/spec-section-diff', 'artifact=ART-SPEC')
        self.assertEqual(data['artifactId'], 'ART-SPEC')
        self.assertEqual(data['start'], 0)

    def test_rtl_structure_diff_page(self):
        data = self.page('/api/v1/rtl-structure-diff', 'artifact=ART-RTL')
        self.assertEqual(data['analysis'], 'syntax candidates; no elaboration')

    def test_pattern_diff_page(self):
        data = self.page('/api/v1/pattern-diff', 'pattern=VP-FIFO-001-01')
        self.assertEqual(data['patternId'], 'VP-FIFO-001-01')

    def test_missing_parameters_are_400_and_unknown_snapshot_409(self):
        status, _ = self.get(f'/api/v1/spec-section-diff?snapshot={self.model.snapshot_id}&artifact=ART-SPEC')
        self.assertEqual(status, 400)
        status, _ = self.get('/api/v1/spec-section-diff?snapshot=' + '0' * 64 + '&artifact=ART-SPEC&revision=HEAD')
        self.assertEqual(status, 409)

    def test_change_items_produced_by_the_real_diff_functions_satisfy_the_item_schemas(self):
        import pattern_diff
        import spec_diff
        sec = lambda first, title, text: [dict(first=first, last=first + 1, title=title, textHash=text, text=text)]
        spec_changes = spec_diff.compare_sections({'REQ-A': sec(1, 'a', 'x'), 'REQ-B': sec(5, 'b', 'y'), 'REQ-C': sec(9, 'c', 'z')},
                                                  {'REQ-A': sec(1, 'a', 'x2'), 'REQ-B': sec(5, 'b', 'y'), 'REQ-D': sec(9, 'd', 'w')})
        self.assertEqual({c['kind'] for c in spec_changes}, {'edit', 'remove', 'add'})
        moved = spec_diff.compare_sections({'REQ-A': sec(1, 'a', 'x'), 'REQ-B': sec(5, 'b', 'y'), 'REQ-C': sec(9, 'c', 'z')},
                                           {'REQ-B': sec(1, 'b', 'y'), 'REQ-A': sec(5, 'a', 'x2'), 'REQ-C': sec(9, 'c', 'z')})
        self.assertTrue({'move', 'move_and_edit'} <= {c['kind'] for c in moved}, moved)
        shifted = spec_diff.compare_sections({'REQ-A': sec(1, 'a', 'x')}, {'REQ-A': sec(3, 'a', 'x')})
        self.assertEqual([c['kind'] for c in shifted], ['position_changed'])
        for change in moved + shifted:
            validator('/api/v1/spec-section-diff', 200).validate({'snapshotId': 's', 'data': dict(
                commit='c', artifactId='A', contentHash='h', total=1, start=0, next=None, scope='x', changes=[change])})
        spec_page = {'snapshotId': 's', 'data': dict(commit='c', artifactId='A', contentHash='h', total=3, start=0, next=None,
                                                    changes=spec_changes, scope='x')}
        validator('/api/v1/spec-section-diff', 200).validate(spec_page)
        pat_changes = pattern_diff.changes({'a': 1, 'b': 2, 'l': [1, 2]}, {'a': 2, 'c': 3, 'l': [2, 1]})
        self.assertTrue({'add', 'remove', 'replace'} <= {c['kind'] for c in pat_changes})
        validator('/api/v1/pattern-diff', 200).validate({'snapshotId': 's', 'data': dict(
            patternId='P', commit='c', total=len(pat_changes), start=0, next=None, changes=pat_changes)})
        bad = dict(spec_page, data=dict(spec_page['data'], changes=[{'id': 'REQ-A', 'kind': 'rename', 'old': [], 'new': []}]))
        self.assertFalse(validator('/api/v1/spec-section-diff', 200).is_valid(bad))
        # The rtl item shape is derived from rtl_diff.compare_units' source; no real multi-node diff is produced here.
        span = {'span': {'startLine': 1}, 'fingerprint': 'f'}
        rtl = {'snapshotId': 's', 'data': dict(commit='c', artifactId='A', contentHash='h', total=1, start=0, next=None, scope='x',
                                              analysis='y', changes=[{'symbol': 'm', 'nodeKind': 'module', 'kind': 'replace', 'old': [span], 'new': [span]}])}
        validator('/api/v1/rtl-structure-diff', 200).validate(rtl)
        rtl['data']['changes'][0]['kind'] = 'move'
        self.assertFalse(validator('/api/v1/rtl-structure-diff', 200).is_valid(rtl))


if __name__ == '__main__':
    unittest.main()
