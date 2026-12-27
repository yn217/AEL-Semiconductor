"""#185: a saved AI draft must not remove source units from the work queue."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


class SourceInventoryCandidateHttp(unittest.TestCase):
    def test_generated_draft_does_not_clear_unprocessed_units(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / 'project'
            shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache'))
            state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
                                                task_providers=(), task_adapters={}, external_send_enabled=False))
            state.publish(model_loader.load(project))

            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass

            with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.project, server.state = project, state
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    def inventory():
                        model = state.versions[0]
                        query = urlencode(dict(snapshot=model.snapshot_id, profile=model.profile,
                                               artifact='ART-SPEC', limit=500))
                        request = Request(f'http://127.0.0.1:{server.server_port}/api/v1/source-inventory?{query}',
                                          headers={'X-SAEL-Session': state.token})
                        with urlopen(request, timeout=60) as response:
                            return json.loads(response.read())['data']

                    before = inventory()
                    touched = {u['id'] for u in before['units'] if 'ANC-SPEC-001' in u['anchorRefs']}
                    self.assertTrue(touched)
                    path = project / '.sael/requirements/REQ-FIFO-001.json'
                    record = json.loads(path.read_text('utf8'))
                    record['extensions'] = {'aiProposal': {'status': 'candidate'}}
                    path.write_text(json.dumps(record, ensure_ascii=False), 'utf8')
                    state.publish(model_loader.load(project))
                    after = inventory()
                    self.assertEqual(after['unitCount'], before['unitCount'])
                    self.assertFalse(any('ANC-SPEC-001' in u['anchorRefs'] for u in after['units']))
                    self.assertTrue(all(u['disposition'] == 'unprocessed' for u in after['units'] if u['id'] in touched))
                finally:
                    server.shutdown()
                    thread.join(2)


if __name__ == '__main__':
    unittest.main()
