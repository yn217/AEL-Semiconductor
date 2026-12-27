"""#115: real responses of POST /api/v1/spec-import (preview, publish, repeat, conflict) satisfy the documented schema."""
import json
import subprocess
import sys
import tempfile
import unittest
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
PATH = '/api/v1/spec-import'


def validator():
    schema = API['paths'][PATH]['post']['responses']['200']['content']['application/json']['schema']
    return Draft202012Validator(dict(schema, components=API['components']))


class SpecImportResponses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        subprocess.run([sys.executable, str(ROOT / 'sael.py'), 'init', '--root', str(self.root)],
                       check=True, capture_output=True)
        self.path = self.root / 'specs' / 'extra.md'
        self.path.write_text('# Extra\n\n## REQ-EXTRA-001 Gate\n\nAccept when enabled.\n', encoding='utf8')
        self.state = serve.State(SimpleNamespace(project=self.root, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        self.model = self.state.publish(model_loader.load(self.root))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.project, self.server.state = self.root, self.state
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), thread.join(timeout=2)))
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def post(self, body):
        headers = {'X-SAEL-Session': self.state.token, 'Content-Type': 'application/json',
                   'Origin': self.base, 'X-SAEL-Confirm': 'yes'}
        try:
            with urlopen(Request(self.base + PATH, data=json.dumps(body).encode(), headers=headers,
                                 method='POST'), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_preview_publish_and_repeat_match_the_schema(self):
        snap, files = self.model.snapshot_id, ['specs/extra.md']
        before = self.path.read_bytes()
        status, preview = self.post({'snapshotId': snap, 'files': files})
        self.assertEqual(status, 200, preview)
        validator().validate(preview)
        self.assertEqual(preview['data']['entries'][0]['state'], 'new')
        self.assertEqual(preview['snapshotId'], snap)
        status, published = self.post({'snapshotId': snap, 'files': files, 'planDigest': preview['data']['planDigest']})
        self.assertEqual(status, 200, published)
        validator().validate(published)
        self.assertNotEqual(published['snapshotId'], snap)          # publishing makes a new snapshot
        self.assertEqual(published['data']['snapshotId'], snap)     # the report keeps the previewed one
        self.assertEqual(self.path.read_bytes(), before)            # source is never modified
        status, again = self.post({'snapshotId': published['snapshotId'], 'files': files})
        self.assertEqual(status, 200, again)
        validator().validate(again)
        self.assertEqual(again['data']['entries'][0]['state'], 'unchanged')
        self.assertEqual(again['data']['planned'], [])

    def test_problem_reports_still_match_the_schema(self):
        self.path.write_text('## REQ-EXTRA-001\n\nFirst.\n\n## REQ-EXTRA-001\n\nSecond.\n', encoding='utf8')
        status, body = self.post({'snapshotId': self.model.snapshot_id, 'files': ['specs/extra.md']})
        self.assertEqual(status, 200, body)
        validator().validate(body)
        self.assertTrue(any('Duplicate requirement ID' in p for p in body['data']['problems']), body)

    def test_error_paths(self):
        snap = self.model.snapshot_id
        self.assertEqual(self.post({'snapshotId': 'a' * 64, 'files': ['specs/extra.md']})[0], 409)
        self.assertEqual(self.post({'snapshotId': snap, 'files': ['../x.md']})[0], 422)
        self.assertEqual(self.post({'snapshotId': snap, 'files': []})[0], 400)
        self.assertEqual(self.post({'snapshotId': snap})[0], 400)

    def test_schema_rejects_bad_reports(self):
        v = validator()
        good = {'snapshotId': 'a' * 64, 'data': {'snapshotId': 'a' * 64, 'profileId': 'p', 'entries': [],
                'problems': [], 'planned': [], 'sourceHashes': {}, 'planDigest': 'b' * 64}}
        self.assertTrue(v.is_valid(good))
        for mutate in (lambda d: d['data'].update(planDigest='zz'),
                       lambda d: d['data'].update(entries=[{'id': 'R', 'state': 'bogus'}]),
                       lambda d: d['data'].pop('problems'),
                       lambda d: d['data'].update(extra=1)):
            bad = json.loads(json.dumps(good))
            mutate(bad)
            self.assertFalse(v.is_valid(bad))


if __name__ == '__main__':
    unittest.main()
