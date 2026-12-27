import base64
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import serve
from pattern_checkpoint import PatternCheckpoints, _pack
from task_dispatch_budget import TaskBudgetExhausted
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit import test_pattern_job_resume as fixtures


class PatternCheckpointTests(unittest.TestCase):
    def test_budget_exhaustion_preserves_unfinished_work(self):
        with TemporaryDirectory() as folder:
            store = PatternCheckpoints(Path(folder) / "jobs.sqlite")
            state, model, task, plan, ranges = fixtures.make()
            state.pattern_checkpoints = store
            job = state.task_jobs["JOB"]
            job["_pat"] = state._new_pattern_state(model, task, plan, ranges)
            state._persist_pattern_job_locked(job)
            with patch.object(serve.task_router, "execute_pattern_assignment",
                              side_effect=TaskBudgetExhausted("budget exhausted")):
                state._run_pattern_task("JOB")
            self.assertEqual(job["state"], "canceled")
            self.assertEqual(job["completedUnits"], 0)
            self.assertEqual(job["data"]["remainingAssignmentCount"], len(plan.assignments))
            self.assertIn("budget exhausted", " ".join(job["diagnostics"]))
            self.assertEqual(self.restore(store).task_jobs["JOB"]["state"], "canceled")

    def restore(self, store, snapshot="snap"):
        state, *_ = fixtures.make()
        state.task_slots.release()
        state.pattern_checkpoints = store
        state.versions = (SimpleNamespace(snapshot_id=snapshot),)
        state._attached_task_model = state.versions[0]
        state.task_jobs = serve.RestoredJobStore(state._restore_one_job)
        for key, summary in store.summaries():
            state.task_jobs[key] = dict(summary, _restorePatternPending=True)
        return state

    def test_restart_retries_only_unfinished_assignments(self):
        with TemporaryDirectory() as folder:
            store = PatternCheckpoints(Path(folder) / "jobs.sqlite")
            state, model, task, plan, ranges = fixtures.make()
            state.pattern_checkpoints = store
            job = state.task_jobs["JOB"]
            job["_pat"] = state._new_pattern_state(model, task, plan, ranges)
            state._persist_pattern_job_locked(job)
            calls = []
            provider = fixtures.PatternJobResume().provider(calls)

            def cancel_after_first(*args, **kwargs):
                result = provider(*args, **kwargs)
                state.cancel_pattern_job("JOB", "snap")
                return result

            with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=cancel_after_first):
                state._run_pattern_task("JOB")
            self.assertEqual(job["state"], "canceled")
            finished = set(job["_pat"]["finished"])
            self.assertTrue(finished)
            self.assertLess(len(finished), len(plan.assignments))
            restored = self.restore(store)
            self.assertEqual(set(restored.task_jobs["JOB"]["_pat"]["finished"]), finished)
            before = list(calls)
            with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=provider):
                restored.resume_pattern_job("JOB", "snap")
                fixtures.PatternJobResume().wait(restored, {"completed", "failed"})
                self.assertTrue(restored.task_slots.acquire(timeout=5))
                restored.task_slots.release()
                with restored.task_lock:
                    pass  # wait for checkpoint publication under the lock
            self.assertEqual(restored.task_jobs["JOB"]["state"], "completed")
            self.assertEqual(len(calls) - len(before), len(plan.assignments) - len(finished))
            self.assertEqual(restored.task_jobs["JOB"]["data"]["status"], "proposed")
            self.assertEqual(self.restore(store).task_jobs["JOB"]["state"], "completed")

    def test_restart_retries_failed_completed_job(self):
        with TemporaryDirectory() as folder:
            store = PatternCheckpoints(Path(folder) / "jobs.sqlite")
            state, model, task, plan, ranges = fixtures.make()
            state.pattern_checkpoints = store
            calls = []
            with patch.object(serve.task_router, "execute_pattern_assignment",
                              side_effect=fixtures.PatternJobResume().provider(calls, fail={"OB-100"})):
                state._run_pattern_task("JOB", model, task, plan, ranges)
            restored = self.restore(store)
            job = restored.task_jobs["JOB"]
            self.assertEqual(job["state"], "completed")
            self.assertEqual(job["completedUnits"], len(plan.assignments) - 1)
            before = list(calls)
            with patch.object(serve.task_router, "execute_pattern_assignment",
                              side_effect=fixtures.PatternJobResume().provider(calls)):
                restored.resume_pattern_job("JOB", "snap")
                fixtures.PatternJobResume().wait(restored, {"completed", "failed"})
                with restored.task_lock:
                    pass  # Wait for the final checkpoint transaction to close.
            self.assertEqual(calls[len(before):], ["OB-100"])
            self.assertEqual(restored.task_jobs["JOB"]["data"]["status"], "proposed")

    def test_corrupt_checkpoint_is_never_resumed(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "jobs.sqlite"
            store = PatternCheckpoints(path)
            state, model, task, plan, ranges = fixtures.make()
            state.pattern_checkpoints = store
            state.task_jobs["JOB"]["_pat"] = state._new_pattern_state(model, task, plan, ranges)
            state._persist_pattern_job_locked(state.task_jobs["JOB"])
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("UPDATE pattern_jobs SET inputs=? WHERE job_id='JOB'", (b"invalid",))
            restored = self.restore(store)
            self.assertIsNone(restored.task_jobs.get("JOB"))

    def test_different_snapshot_is_stale(self):
        with TemporaryDirectory() as folder:
            store = PatternCheckpoints(Path(folder) / "jobs.sqlite")
            state, model, task, plan, ranges = fixtures.make()
            state.pattern_checkpoints = store
            state.task_jobs["JOB"]["_pat"] = state._new_pattern_state(model, task, plan, ranges)
            state._persist_pattern_job_locked(state.task_jobs["JOB"])
            restored = self.restore(store, "newer")
            self.assertEqual(restored.task_jobs["JOB"]["state"], "stale")
            self.assertIn("snapshotが変わりました", restored.task_jobs["JOB"]["message"])
            with self.assertRaises(serve.Changed):
                restored.resume_pattern_job("JOB", "snap")


class PatternContextDigestTests(unittest.TestCase):
    def saved(self, folder):
        path = Path(folder) / "jobs.sqlite"
        store = PatternCheckpoints(path)
        state, model, task, plan, ranges = fixtures.make()
        state.pattern_checkpoints = store
        state.task_jobs["JOB"]["_pat"] = state._new_pattern_state(model, task, plan, ranges)
        state._persist_pattern_job_locked(state.task_jobs["JOB"])
        return path, store

    def rewrite_inputs(self, path, store, mutate):
        inputs, _ = store.load("JOB")
        mutate(inputs)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE pattern_jobs SET inputs=? WHERE job_id='JOB'", (_pack(inputs),))

    def restored(self, store):
        return PatternCheckpointTests().restore(store).task_jobs.get("JOB")

    def test_untouched_checkpoint_restores(self):
        with TemporaryDirectory() as folder:
            path, store = self.saved(folder)
            self.assertIsNotNone(self.restored(store))

    def test_context_changed_with_valid_checksum_is_not_resumed(self):
        with TemporaryDirectory() as folder:
            path, store = self.saved(folder)

            def mutate(inputs):
                key = next(iter(inputs["context"]))
                data = bytearray(base64.b64decode(inputs["context"][key]))
                data[0] ^= 1
                inputs["context"][key] = base64.b64encode(bytes(data)).decode("ascii")
            self.rewrite_inputs(path, store, mutate)
            self.assertIsNone(self.restored(store))

    def test_missing_context_range_is_not_resumed(self):
        with TemporaryDirectory() as folder:
            path, store = self.saved(folder)
            self.rewrite_inputs(path, store, lambda i: i["context"].pop(next(iter(i["context"]))))
            self.assertIsNone(self.restored(store))

    def test_plan_digest_mismatch_is_not_resumed(self):
        with TemporaryDirectory() as folder:
            path, store = self.saved(folder)
            self.rewrite_inputs(path, store, lambda i: i["plan"]["plan"].update(task_digest="0" * 64))
            self.assertIsNone(self.restored(store))


if __name__ == "__main__":
    unittest.main()
