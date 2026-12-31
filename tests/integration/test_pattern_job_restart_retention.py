"""#184: interrupted product jobs survive checkpoint history cleanup and restart."""
import sys
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import serve
from unit import test_pattern_job_resume as pattern_fixture


class PatternJobRestartRetention(unittest.TestCase):
    def test_checkpoint_resumes_in_a_distinct_process(self):
        worker = ROOT / "tests/integration/pattern_restart_worker.py"
        def run(*args):
            result = subprocess.run([sys.executable, str(worker), *args], cwd=ROOT,
                                    capture_output=True, text=True, timeout=30, check=True)
            return json.loads(result.stdout.splitlines()[-1])
        with tempfile.TemporaryDirectory() as directory:
            first = run(directory, "start")
            self.assertEqual(first["state"], "canceled")
            self.assertGreater(first["data"]["remainingAssignmentCount"], 0)
            final = run(directory, "resume", first["jobId"])
            self.assertEqual(final["state"], "completed")
            self.assertEqual(final["data"]["remainingAssignmentCount"], 0)
            calls = first["calls"] + final["calls"]
            self.assertEqual(len(calls), len(set(calls)))
            self.assertEqual(len(calls), 3)
            obligations = first["obligations"] + final["obligations"]
            self.assertEqual(sorted(obligations), [f"OB-{i:03}" for i in range(120)])

    def test_canceled_job_survives_history_cleanup_and_resumes_after_restart(self):
        fixture, model, task, plan, ranges = pattern_fixture.make(120)
        with tempfile.TemporaryDirectory() as directory:
            options = SimpleNamespace(project=Path(directory), profile=None, server_port=8765,
                task_cache=Path(directory) / "jobs.sqlite", task_providers=fixture.task_providers,
                task_adapters=fixture.task_adapters)
            state = serve.State(options)
            state.versions = (model,)
            state._attach_task_models(model)
            state.task_plans[task.task_id] = (model, task, plan, ranges)
            calls = []
            execute = pattern_fixture.PatternJobResume().provider(calls)

            def interrupt(*args, **kwargs):
                result = execute(*args, **kwargs)
                job_id = next(iter(state.task_jobs))
                state.cancel_pattern_job(job_id, model.snapshot_id)
                return result

            def wait_for(current, job_id, terminal):
                deadline = time.monotonic() + 10
                while current.task_jobs[job_id]["state"] not in terminal:
                    if time.monotonic() >= deadline:
                        self.fail("pattern worker did not stop")
                    time.sleep(0.01)

            with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=interrupt):
                job_id = state.execute_pattern_task({"taskId": task.task_id,
                                                    "snapshotId": model.snapshot_id})["jobId"]
                wait_for(state, job_id, {"canceled", "failed"})
            job = state.task_jobs[job_id]
            self.assertEqual(job["state"], "canceled")
            self.assertEqual(job["data"]["finishedAssignmentCount"], 1)
            self.assertEqual(job["data"]["remainingAssignmentCount"], 2)
            inputs, progress = state.pattern_checkpoints.load(job_id)
            summary = {k: job[k] for k in ("jobId", "taskId", "snapshotId", "profileId", "state",
                                          "completedUnits", "totalUnits", "message")}
            partial = dict(summary, jobId="PARTIAL", state="completed")
            state.pattern_checkpoints.save("PARTIAL", partial, dict(progress, failed=[1]), inputs)
            # Completed history must never evict a resumable checkpoint.
            for i in range(34):
                other = dict(summary, jobId=f"OLD-{i}", state="completed")
                state.pattern_checkpoints.save(other["jobId"], other, dict(progress, failed=[]), inputs)
            restarted = serve.State(options)
            self.assertIn(("PARTIAL", "completed"),
                          [(key, value["state"]) for key, value in restarted.pattern_checkpoints.summaries()])
            restarted.versions = (model,)
            restarted._attach_task_models(model)
            restored = restarted.task_job(job_id, model.snapshot_id)
            self.assertEqual(restored["state"], "canceled")
            self.assertEqual(restored["data"]["remainingAssignmentCount"], 2)
            with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=execute):
                restarted.resume_pattern_job(job_id, model.snapshot_id)
                wait_for(restarted, job_id, {"completed", "failed"})
            final = restarted.task_job(job_id, model.snapshot_id)
            self.assertEqual(final["state"], "completed")
            self.assertEqual(final["data"]["remainingAssignmentCount"], 0)
            self.assertEqual(len(calls), len(set(calls)))
            self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
