"""#184: cancel/resume of a pattern-generation job through the real HTTP routes, with a fake offline provider."""
import json
import shutil
import sys
import tempfile
import time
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
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import serve
from task_router import ProviderSpec
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from unit.test_pattern_task import LocalPatternProvider, approved_offline_policy

API = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf8"))


def validator(path, status):
    schema = API["paths"][path]["post"]["responses"][str(status)]["content"]["application/json"]["schema"]
    return Draft202012Validator(dict(schema, components=API["components"]))


class PatternJobHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(cls.tmp.name) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        provider = LocalPatternProvider()
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(ProviderSpec("MODEL-B", provider.model_id, frozenset({"propose_pattern"}), 500_000,
                                         frozenset({"internal"}), is_local=True),),
            task_adapters={"MODEL-B": provider}, external_send_enabled=False,
            ai_work_policy=approved_offline_policy()))
        cls.model = cls.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.project, cls.server.state = cls.state.project, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.tmp.cleanup()

    def post(self, path, body):
        headers = {"X-SAEL-Session": self.state.token, "Content-Type": "application/json",
                   "Origin": self.base, "X-SAEL-Confirm": "yes"}
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urlopen(request, timeout=15) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def finished_job(self):
        status, plan = self.post("/api/v1/tasks/patterns/plan",
            {"snapshotId": self.model.snapshot_id, "requirementIds": ["REQ-FIFO-001"], "externalAllowed": False})
        self.assertEqual(status, 200, plan)
        entry = self.state.task_plans[plan["data"]["taskId"]]
        status, job = self.post("/api/v1/tasks/patterns/execute",
            {"taskId": plan["data"]["taskId"], "snapshotId": self.model.snapshot_id})
        self.assertEqual(status, 202, job)
        job_id = job["data"]["jobId"]
        self.entry = entry
        end = time.monotonic() + 10
        while self.state.task_jobs[job_id]["state"] not in {"completed", "failed"}:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        return job_id

    def test_cancel_and_resume_routes_return_documented_job_shapes(self):
        job_id = self.finished_job()
        snap = self.model.snapshot_id
        cancel = f"/api/v1/tasks/patterns/jobs/{job_id}/cancel"
        status, body = self.post(cancel, {"snapshotId": snap})
        self.assertEqual(status, 200, body)
        self.assertEqual(list(validator("/api/v1/tasks/patterns/jobs/{jobId}/cancel", 200).iter_errors(body)), [])
        self.assertEqual(body["data"]["state"], "completed")                           # cancel after completion changes nothing
        resume = f"/api/v1/tasks/patterns/jobs/{job_id}/resume"
        status, body = self.post(resume, {"snapshotId": snap})
        self.assertEqual(status, 409, body)                                            # a completed job released its context
        model, task, plan, ranges = self.entry
        pattern = serve.State._new_pattern_state(model, task, plan, ranges)
        self.state.task_jobs[job_id].update(state="canceled", _pat=pattern)            # a canceled job keeps its context
        status, body = self.post(resume, {"snapshotId": snap})
        self.assertEqual(status, 202, body)
        self.assertEqual(list(validator("/api/v1/tasks/patterns/jobs/{jobId}/resume", 202).iter_errors(body)), [])
        end = time.monotonic() + 10
        while self.state.task_jobs[job_id]["state"] not in {"completed", "failed"}:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        self.assertEqual(self.state.task_jobs[job_id]["state"], "completed")

    def test_wrong_snapshot_unknown_job_and_rtl_job_are_conflicts_and_bad_bodies_are_rejected(self):
        job_id = self.finished_job()
        status, _ = self.post(f"/api/v1/tasks/patterns/jobs/{job_id}/cancel", {"snapshotId": "other"})
        self.assertEqual(status, 409)
        status, _ = self.post("/api/v1/tasks/patterns/jobs/JOB-NONE/resume", {"snapshotId": self.model.snapshot_id})
        self.assertEqual(status, 409)
        status, _ = self.post(f"/api/v1/tasks/patterns/jobs/{job_id}/cancel", {"snapshotId": 3})
        self.assertEqual(status, 422)
        status, _ = self.post(f"/api/v1/tasks/patterns/jobs/{job_id}/cancel", {"snapshotId": "x", "extra": 1})
        self.assertEqual(status, 422)
        for state in ("completed", "canceled"):
            self.state.task_jobs[job_id]["state"] = state
            for action in ("cancel", "resume"):
                status, _ = self.post(f"/api/v1/tasks/rtl/jobs/{job_id}/{action}", {"snapshotId": self.model.snapshot_id})
                self.assertEqual(status, 409, (state, action))                         # a pattern job is never driven as an RTL job
            self.assertEqual(self.state.task_jobs[job_id]["state"], state)

    def test_completed_pattern_job_is_restored_by_a_new_state(self):
        job_id = self.finished_job()
        original = self.state.task_job(job_id, self.model.snapshot_id)
        # Wait for the worker's final checkpoint transaction.
        self.assertTrue(self.state.task_slots.acquire(timeout=10))
        self.state.task_slots.release()
        with self.state.task_lock:
            pass
        restarted = serve.State(SimpleNamespace(project=self.state.project, profile=None,
            server_port=8765, task_cache=self.state.task_cache))
        restarted.publish(model_loader.load(self.state.project))
        restored = restarted.task_job(job_id, self.model.snapshot_id)
        self.assertEqual(restored["state"], "completed")
        self.assertEqual(restored["data"], original["data"])


if __name__ == "__main__":
    unittest.main()
