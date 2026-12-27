"""C13 (#140): canceled or failed reindexing must keep serving the previously
published snapshot, and only switch to a new one after a successful publish.

Uses the same in-process HTTP server pattern as test_browse_http.py. No
Playwright: tests/viewer_index_cancel.py already covers the browser-driven
happy path for cancellation and needs Playwright, which is not available in
this environment, so this file drives the same server-side job state machine
(serve.State._start_index_job / cancel_index_job) over plain HTTP instead.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event, Thread
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import model_loader
import serve
import source_index


class IndexJobResilienceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ael-c13-"))
        self.project = self.tmp / "sync_fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", self.project,
                         ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        base = model_loader.load(self.project)
        from types import SimpleNamespace
        server_ns = SimpleNamespace(project=self.project, profile=None, server_port=0,
                                     task_providers=(), task_adapters={})
        self.state = serve.State(server_ns)
        self.first_model = self.state.publish(base)
        self.first_snapshot_id = self.first_model.snapshot_id

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.project = self.project
        self.server.state = self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def get(self, path):
        request = Request(self.base_url + path, headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read())

    def post(self, path, body):
        request = Request(self.base_url + path, data=json.dumps(body).encode(),
                           method="POST", headers={"Content-Type": "application/json",
                                                    "Origin": self.base_url,
                                                    "X-SAEL-Confirm": "yes",
                                                    "X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read())

    def wait_job(self, job_id, state, timeout=5):
        import time
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self.get(f"/api/v1/index/jobs/{job_id}")["data"]
            if last["state"] == state:
                return last
            time.sleep(0.02)
        self.fail(f"job {job_id} did not reach {state}, last={last}")

    def test_cancel_keeps_previous_snapshot(self):
        entered = Event()
        release = Event()

        def slow_load(project, profile=None, *args, cancel_event=None, **kwargs):
            entered.set()
            if not release.wait(timeout=5):
                raise TimeoutError("test did not release the blocked load")
            raise source_index.IndexCancelled("project indexing canceled")

        with patch.object(model_loader, "load", side_effect=slow_load):
            job_id = self.state._start_index_job(force=True)
            self.assertTrue(entered.wait(timeout=5))
            # Old snapshot must still be the one in effect while a reindex is in flight.
            self.assertEqual(self.state.versions[0].snapshot_id, self.first_snapshot_id)
            self.post("/api/v1/index/cancel", {"jobId": job_id})
            release.set()
            job = self.wait_job(job_id, "canceled")
        self.assertIn("公開済みsnapshot", job["message"])
        self.assertEqual(self.state.versions[0].snapshot_id, self.first_snapshot_id)
        snap = self.get("/api/snapshot")
        self.assertEqual(snap["snapshotId"], self.first_snapshot_id)

    def test_load_failure_keeps_previous_snapshot(self):
        with patch.object(model_loader, "load", side_effect=ValueError("simulated parse failure")):
            job_id = self.state._start_index_job(force=True)
            job = self.wait_job(job_id, "failed")
        self.assertIn("公開済みsnapshot", job["message"])
        self.assertEqual(self.state.versions[0].snapshot_id, self.first_snapshot_id)
        snap = self.get("/api/snapshot")
        self.assertEqual(snap["snapshotId"], self.first_snapshot_id)

    def test_deleted_source_keeps_previous_snapshot_until_restored(self):
        rtl_path = self.project / "rtl" / "sync_fifo.sv"
        original = rtl_path.read_bytes()
        rtl_path.unlink()
        entered, release = Event(), Event()
        real_load = model_loader.load

        def gated_load(*args, **kwargs):
            entered.set()
            release.wait(timeout=5)
            return real_load(*args, **kwargs)

        with patch.object(model_loader, "load", side_effect=gated_load):
            job_id = self.state._start_index_job(force=True, verify=True)
            try:
                self.assertTrue(entered.wait(timeout=5))
                self.assertEqual(self.get("/api/snapshot")["snapshotId"], self.first_snapshot_id)
            finally:
                release.set()
            job = self.wait_job(job_id, "failed")
        self.assertIn("登録原文", job["message"])
        self.assertEqual(self.get("/api/snapshot")["snapshotId"], self.first_snapshot_id)
        rtl_path.write_bytes(original)
        job_id = self.state._start_index_job(force=True, verify=True)
        self.wait_job(job_id, "completed")
        self.assertEqual(self.state.versions[0].snapshot_id, self.first_snapshot_id)

    def test_failed_reindex_is_reported_by_v1_current_snapshot(self):
        profile = self.first_model.profile
        url = f"/api/v1/snapshots/current?profile={profile}"
        before = self.get(url)["data"]["indexState"]
        rtl_path = self.project / "rtl" / "sync_fifo.sv"
        original = rtl_path.read_bytes()
        rtl_path.unlink()
        job_id = self.state._start_index_job(force=True, verify=True)
        self.wait_job(job_id, "failed")
        current = self.get(url)["data"]
        self.assertEqual(current["snapshotId"], self.first_snapshot_id)
        self.assertEqual(current["indexState"], "failed")
        rtl_path.write_bytes(original)
        job_id = self.state._start_index_job(force=True, verify=True)
        self.wait_job(job_id, "completed")
        self.assertEqual(self.get(url)["data"]["indexState"], before)

    def test_successful_reindex_switches_snapshot_only_after_publish(self):
        rtl_path = self.project / "rtl" / "sync_fifo.sv"
        rtl_path.write_text(rtl_path.read_text(encoding="utf8") + "\n// cosmetic change for C13\n",
                             encoding="utf8")
        job_id = self.state._start_index_job(force=True, verify=True)
        job = self.wait_job(job_id, "completed")
        self.assertNotEqual(job["snapshotId"], self.first_snapshot_id)
        self.assertEqual(self.state.versions[0].snapshot_id, job["snapshotId"])
        # api/snapshot always reflects the latest published version, which by
        # now is the new one; the in-flight assertion above already covered
        # "old snapshot stays visible until publish completes".
        self.assertEqual(self.get("/api/snapshot")["snapshotId"], job["snapshotId"])


if __name__ == "__main__":
    unittest.main()
