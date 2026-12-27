"""#20 完了条件1b: retained versions (current + previous) are served; discarded ones return 404 with a reindex hint."""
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
import json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


class SnapshotRetentionHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.project = Path(cls.tmp.name) / 'project'
        shutil.copytree(ROOT / 'examples/sync_fifo', cls.project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        cls.state = serve.State(SimpleNamespace(project=cls.project, profile=None, server_port=8765,
            task_providers=(), task_adapters={}, external_send_enabled=False))
        spec = cls.project / 'specs' / 'fifo.md'
        cls.first = cls.state.publish(model_loader.load(cls.project))
        spec.write_text(spec.read_text(encoding='utf8') + '\n<!-- revision 2 -->\n', encoding='utf8')
        cls.second = cls.state.publish(model_loader.load(cls.project))
        spec.write_text(spec.read_text(encoding='utf8') + '\n<!-- revision 3 -->\n', encoding='utf8')
        cls.third = cls.state.publish(model_loader.load(cls.project))
        assert len({cls.first.snapshot_id, cls.second.snapshot_id, cls.third.snapshot_id}) == 3

        class Handler(serve.Handler):
            def log_message(self, *_a):
                pass
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.project, cls.server.state = cls.project, cls.state
        Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def get(self, snapshot_id):
        query = urlencode(dict(snapshot=snapshot_id, profile=self.third.profile, limit='1'))
        headers = {'X-SAEL-Session': self.state.token}
        try:
            with urlopen(Request(f'{self.base}/api/v1/patterns?{query}', headers=headers), timeout=60) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def test_current_and_previous_snapshots_are_served(self):
        self.assertEqual(self.get(self.third.snapshot_id)[0], 200)
        self.assertEqual(self.get(self.second.snapshot_id)[0], 200)

    def test_discarded_snapshot_is_404_with_reindex_hint(self):
        status, body = self.get(self.first.snapshot_id)
        self.assertEqual(status, 404)
        self.assertEqual(body['code'], 'HTTP_404')
        self.assertIn('reindex', body['message'])
        self.assertFalse(body['retryable'])


if __name__ == '__main__':
    unittest.main()
