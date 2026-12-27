"""#115: real responses of browse source-map, impact-ranges and verification-ranges satisfy the documented schemas."""
import json
import struct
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf8'))
SOURCE_MAP = '/api/browse/{snapshot}/source-map'
IMPACT = '/api/browse/{snapshot}/impact-ranges/{requirement}'
VERIFY = '/api/browse/{snapshot}/verification-ranges/{requirement}'


def validator(path, media='application/json'):
    schema = API['paths'][path]['get']['responses']['200']['content'][media]['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class BrowseRangeResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = ROOT / 'examples/sync_fifo'
        base = model_loader.load(project)
        for i in range(520):    # past EAGER_LIMIT, so a windowed browse index exists
            rid = f'REQ-HTTP-{i:04}'
            base.records[rid] = {'id': rid, 'kind': 'Requirement', 'lifecycle': 'active', 'title': 'Large catalog',
                'statement': 'x', 'verificationScope': 'leaf', 'sourceAnchors': [], 'acceptance': [],
                'applicability': {'profiles': [base.profile]}, 'requiredRelations': []}
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        cls.model = cls.state.publish(base)
        assert cls.model.browse is not None

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = cls.state.project, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}/api/browse/{cls.model.snapshot_id}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def get(self, path):
        try:
            with urlopen(Request(self.base + path, headers={'X-SAEL-Session': self.state.token}), timeout=30) as r:
                return r.status, r.headers.get_content_type(), r.read()
        except HTTPError as error:
            return error.code, None, error.read()

    def json(self, path):
        status, media, body = self.get(path)
        self.assertEqual((status, media), (200, 'application/json'), body[:200])
        return json.loads(body)

    def test_impact_overview_is_version_bound_and_bounded(self):
        source = self.model.sources['ART-RTL']
        path = '/impact-overview/REQ-FIFO-002?artifact=ART-RTL&hash=' + source.hash + '&state=all'
        data = self.json(path)
        validator('/api/browse/{snapshot}/impact-overview/{requirement}').validate(data)
        self.assertEqual((data['artifactId'], data['contentHash'], data['lines']),
                         ('ART-RTL', source.hash, source.lines))
        self.assertEqual(len(data['buckets']), min(512, source.lines))
        self.assertTrue(any(data['buckets']))
        self.assertEqual(self.get(path.replace(source.hash, '0' * 64))[0], 409)
        self.assertEqual(self.get(path.replace('state=all', 'state=invalid'))[0], 400)

    def test_source_map(self):
        window = self.json('/source-map?artifact=ART-RTL&first=20&last=30')
        validator(SOURCE_MAP).validate(window)
        self.assertIn(26, window)
        self.assertEqual(window, sorted(set(window)))
        self.assertTrue(all(20 <= line <= 30 for line in window))
        validator(SOURCE_MAP).validate(self.json('/source-map?artifact=ART-RTL&first=1&last=3'))   # empty window

    def test_impact_ranges_in_all_three_formats(self):
        query = '/impact-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=100'
        full = self.json(query)
        validator(IMPACT).validate(full)
        self.assertEqual(full[0]['id'], 'ANC-RTL-WR-ACCEPT')
        packed = self.json(query + '&format=span4')
        validator(IMPACT).validate(packed)
        self.assertEqual(packed['spans'], [v for r in full for v in
                         (r['snapshot']['span'][k] for k in ('startLine', 'startColumn', 'endLine', 'endColumn'))])
        status, media, raw = self.get(query + '&format=f64le')
        self.assertEqual((status, media), (200, 'application/octet-stream'))
        self.assertEqual(len(raw) % 32, 0)
        self.assertEqual(list(struct.unpack(f'<{len(raw) // 8}d', raw)), [float(v) for v in packed['spans']])

    def test_verification_ranges_and_filters(self):
        sva = self.json('/verification-ranges/REQ-FIFO-003-A?artifact=ART-SVA&first=1&last=100&kind=sva')
        validator(VERIFY).validate(sva)
        self.assertTrue(sva)
        self.assertTrue(all(r['artifact'] == 'ART-SVA' for r in sva))
        validator(VERIFY).validate(self.json('/verification-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=100&columns=1'))
        validator(VERIFY).validate(self.json('/verification-ranges/REQ-FIFO-003-A?artifact=ART-SVA&first=1&last=100&kind=sva&format=span4'))

    def test_filtered_range_variants_match_the_schema(self):
        for query in ('/impact-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=100&approved=1',
                      '/impact-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=100&proposed=1',
                      '/impact-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=26&last=26&columnFirst=1&columnLast=80',
                      '/impact-ranges/REQ-FIFO-002?artifact=ART-RTL&first=1&last=100'):
            validator(IMPACT).validate(self.json(query))
        status, media, raw = self.get('/impact-ranges/REQ-FIFO-002?artifact=ART-RTL&first=1&last=100&format=f64le')
        self.assertEqual((status, media, len(raw) % 32), (200, 'application/octet-stream', 0))   # possibly empty body

    def test_selection_page_building_and_busy_replies_match_their_schemas(self):
        path = '/selection-page?artifact=ART-RTL&first=1&column=1&last=5&endColumn=1'
        schema = API['paths']['/api/browse/{snapshot}/selection-page']['get']['responses']
        for state, code in (('building', '202'), ('busy', '429')):
            with patch.object(self.model.browse, 'warm_selection', return_value=state):
                status, media, body = self.get(path)
            self.assertEqual(status, int(code), body)
            Draft202012Validator(schema[code]['content']['application/json']['schema']).validate(json.loads(body))
            self.assertEqual(json.loads(body), {'state': state})

    def test_error_paths(self):
        self.assertEqual(self.get('/impact-ranges/REQ-NONE?artifact=ART-RTL&first=1&last=100')[0], 404)
        self.assertEqual(self.get('/impact-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=400')[0], 400)
        self.assertEqual(self.get('/source-map?artifact=ART-RTL&first=1&last=400')[0], 400)
        self.assertEqual(self.get('/source-map?artifact=ART-RTL&first=0&last=3')[0], 400)
        self.assertEqual(self.get('/verification-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=9&kind=uvm')[0], 400)

    def test_schemas_reject_bad_shapes(self):
        self.assertFalse(validator(SOURCE_MAP).is_valid([0]))
        self.assertFalse(validator(IMPACT).is_valid({'format': 'f64le', 'spans': []}))
        self.assertFalse(validator(IMPACT).is_valid([{'id': 'A', 'kind': 'Trace', 'valid': True, 'artifact': 'X',
            'snapshot': {'span': {'startLine': 1, 'startColumn': 1, 'endLine': 1, 'endColumn': 2}}}]))


if __name__ == '__main__':
    unittest.main()
