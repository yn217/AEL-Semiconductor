"""Exercise the read-only draft validator through the authenticated API."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import serve
import model_loader
from sael.source.spec_editor_window import read_window

ROOT = Path(__file__).resolve().parents[2]


class SpecEditorValidateHttp(unittest.TestCase):
    def test_valid_and_foreign_profile(self):
        with TemporaryDirectory() as folder:
            project = Path(folder) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache'))
            state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765))
            model = model_loader.load(project)
            state.publish(model)
            anchor = model.records['ANC-SPEC-001']
            artifact = anchor['artifact']
            page = read_window(model, artifact, anchor_ids=['ANC-SPEC-001'])
            mapping = page['elements'][0]['sourceMap']
            draft = dict(draftId='draft:1', artifactId=artifact, baseSnapshotId=model.snapshot_id,
                baseDigest=page['baseDigest'], revision=1, status='dirty', diagnostics=[], operations=[dict(
                    id='draft:op', kind='replace_span', targetAnchorRef='ANC-SPEC-001',
                    expectedOldDigest=mapping['digest'], range=mapping['byteSpan'], replacement='candidate',
                    affectedEntityRefs=[])])

            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass

            with serve.ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.project, server.state = project, state
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f'http://127.0.0.1:{server.server_port}/api/v1/spec-editor/validate'
                    headers = {'Content-Type': 'application/json', 'X-SAEL-Session': state.token,
                               'X-SAEL-Confirm': 'yes', 'Origin': f'http://127.0.0.1:{server.server_port}'}
                    def post(profile):
                        body = json.dumps(dict(snapshotId=model.snapshot_id, profileId=profile, draft=draft)).encode()
                        return urlopen(Request(url, data=body, headers=headers), timeout=30)
                    with post(model.profile) as response:
                        self.assertEqual(json.load(response)['state'], 'valid')
                    with self.assertRaises(HTTPError) as caught:
                        post('other')
                    self.assertEqual(caught.exception.code, 409)
                finally:
                    server.shutdown()
                    thread.join()
