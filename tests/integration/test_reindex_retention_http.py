"""Published snapshot stays available through failed or canceled reindexing."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve
import source_index


class ReindexRetentionHttpTest(unittest.TestCase):
    def test_failure_cancel_deletion_and_success(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / 'project'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
                server.project = project
                server.state = state = serve.State(server)
                old = state.refresh()
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                base = f'http://127.0.0.1:{server.server_port}'

                def request(path, body=None):
                    headers = {'X-SAEL-Session': state.token}
                    if body is not None:
                        headers.update({'Content-Type': 'application/json', 'Origin': base,
                                        'X-SAEL-Confirm': 'yes'})
                    req = Request(base + path, headers=headers,
                                  data=json.dumps(body).encode() if body is not None else None)
                    with urlopen(req, timeout=15) as response:
                        return json.load(response)

                def assert_old():
                    self.assertIs(state.versions[0], old)
                    self.assertEqual(request('/api/status')['snapshotId'], old.snapshot_id)
                    self.assertEqual(request('/api/snapshot')['snapshotId'], old.snapshot_id)

                def finish(job_id):
                    state.index_thread.join(timeout=30)
                    self.assertFalse(state.index_thread.is_alive())
                    return request('/api/v1/index/jobs/' + job_id)['data']

                try:
                    with patch.object(serve.model_loader, 'load', side_effect=RuntimeError('test failure')):
                        job = finish(state._start_index_job(force=True))
                    self.assertEqual(job['state'], 'failed')
                    assert_old()

                    spec = project / 'specs/fifo.md'
                    spec.write_bytes(spec.read_bytes() + b'\n<!-- revision -->\n')
                    # Failure during the final attachment must also leave
                    # the published version untouched.
                    with patch.object(state, '_attach_task_models', side_effect=ValueError('attachment failed')):
                        job = finish(state._start_index_job(force=True))
                    self.assertEqual(job['state'], 'failed')
                    assert_old()

                    entered = Event()

                    def cancelable_load(*args, cancel_event=None, **kwargs):
                        entered.set()
                        if not cancel_event.wait(timeout=10):
                            raise TimeoutError('cancel not received')
                        raise source_index.IndexCancelled('canceled')

                    with patch.object(serve.model_loader, 'load', side_effect=cancelable_load):
                        job_id = state._start_index_job(force=True)
                        self.assertTrue(entered.wait(timeout=5))
                        assert_old()
                        result = request('/api/v1/index/cancel', {'jobId': job_id})
                        self.assertEqual(result['data']['state'], 'cancelling')
                        job = finish(job_id)
                    self.assertEqual(job['state'], 'canceled')
                    assert_old()

                    source = project / 'rtl/sync_fifo.sv'
                    original = source.read_bytes()
                    source.unlink()
                    job = finish(state._start_index_job(force=True))
                    self.assertEqual(job['state'], 'failed')
                    self.assertIn('登録原文', job['message'])
                    assert_old()
                    source.write_bytes(original)

                    entered, release = Event(), Event()
                    real_load = serve.model_loader.load

                    def gated_load(*args, **kwargs):
                        entered.set()
                        if not release.wait(timeout=10):
                            raise TimeoutError('publication gate not released')
                        return real_load(*args, **kwargs)

                    attaching, finish_attach, cancel_started = Event(), Event(), Event()
                    real_attach = state._attach_task_models
                    cancel_result = []

                    def gated_attach(model):
                        attaching.set()
                        if not finish_attach.wait(timeout=10):
                            raise TimeoutError('attachment gate not released')
                        return real_attach(model)

                    def late_cancel():
                        cancel_started.set()
                        try:
                            request('/api/v1/index/cancel', {'jobId': job_id})
                            cancel_result.append(202)
                        except HTTPError as error:
                            cancel_result.append(error.code)

                    with patch.object(serve.model_loader, 'load', side_effect=gated_load), \
                            patch.object(state, '_attach_task_models', side_effect=gated_attach):
                        job_id = state._start_index_job(force=True)
                        try:
                            self.assertTrue(entered.wait(timeout=5))
                            assert_old()
                            release.set()
                            self.assertTrue(attaching.wait(timeout=15))
                            cancel_thread = Thread(target=late_cancel, daemon=True)
                            cancel_thread.start()
                            self.assertTrue(cancel_started.wait(timeout=5))
                        finally:
                            release.set()
                            finish_attach.set()
                        job = finish(job_id)
                        cancel_thread.join(timeout=10)
                    self.assertEqual(cancel_result, [409])
                    self.assertEqual(job['state'], 'completed')
                    self.assertNotEqual(job['snapshotId'], old.snapshot_id)
                    self.assertEqual(request('/api/status')['snapshotId'], job['snapshotId'])
                    self.assertEqual(request('/api/snapshot')['snapshotId'], job['snapshotId'])
                finally:
                    server.shutdown()
                    thread.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
