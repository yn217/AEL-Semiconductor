from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import shutil
import sys
import unittest
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import artifact_refresh
import model_loader
import serve
from source_index import Changed


class ArtifactRefreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'project'
        shutil.copytree(ROOT / 'examples/sync_fifo', self.root)
        self.source = self.root / 'rtl/sync_fifo.sv'
        with self.source.open('ab') as stream:
            stream.write(b'\n// source revision\n')
        self.model = model_loader.load(self.root, verify=True)

    def test_reviewed_update_preserves_source_and_invalidates_old_ranges(self):
        original = self.source.read_bytes()
        plan, _ = artifact_refresh.plan(self.model, 'ART-RTL', 'Review source revision')
        result = artifact_refresh.apply(self.model, 'ART-RTL', 'Review source revision', plan['planDigest'])
        record = json.loads((self.root / plan['sidecar']).read_text(encoding='utf8'))
        self.assertEqual(record['revision'], plan['oldRevision'] + 1)
        self.assertEqual(record['contentHash'], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.source.read_bytes(), original)
        self.assertTrue(Path(result['audit']).is_file())
        current = model_loader.load(self.root, verify=True)
        self.assertNotIn('ART-RTL', current.stale)
        self.assertTrue(any(a.get('artifact') == 'ART-RTL' and aid not in current.resolved
                            for aid, a in current.records.items() if a['kind'] == 'Anchor'))

    def test_changed_source_rejects_old_plan(self):
        plan, _ = artifact_refresh.plan(self.model, 'ART-RTL', 'Review')
        with self.source.open('ab') as stream:
            stream.write(b'// another revision\n')
        with self.assertRaisesRegex(Changed, 'plan changed'):
            artifact_refresh.apply(self.model, 'ART-RTL', 'Review', plan['planDigest'])

    def test_reason_and_stale_artifact_required(self):
        with self.assertRaises(ValueError):
            artifact_refresh.plan(self.model, 'ART-RTL', '')
        with self.assertRaises(ValueError):
            artifact_refresh.plan(self.model, 'ART-SPEC', 'Review')

    def test_http_preview_confirm_and_publish(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project, server.profile = self.root, None
            server.state = serve.State(server)
            current = server.state.publish(self.model)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f'http://127.0.0.1:{server.server_port}'
            def post(body):
                req = Request(origin + '/api/v1/artifact-refresh', data=json.dumps(body).encode(),
                    headers={'Origin': origin, 'Content-Type': 'application/json',
                             'X-SAEL-Session': server.state.token, 'X-SAEL-Confirm': 'yes'})
                with urlopen(req) as response:
                    return json.load(response)['data']
            try:
                body = dict(snapshotId=current.snapshot_id, artifactId='ART-RTL', reason='Reviewed')
                preview = post(body)
                with self.assertRaises(HTTPError) as error:
                    post(dict(body, planDigest='incorrect'))
                self.assertEqual(error.exception.code, 409)
                result = post(dict(body, planDigest=preview['planDigest']))
                self.assertNotEqual(result['newSnapshotId'], current.snapshot_id)
                self.assertNotIn('ART-RTL', server.state.versions[0].stale)
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    unittest.main()
