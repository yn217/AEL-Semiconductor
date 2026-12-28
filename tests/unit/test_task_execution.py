"""Large RTL assignments execute concurrently with a strict per-job bound."""
from pathlib import Path
from dataclasses import replace
from threading import Event, Lock, Thread
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import sys
import sqlite3
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import serve
from task_router import ContextSlice, ProviderSpec, TaskRequest, TaskRouter


class TaskExecutionTests(unittest.TestCase):
    def test_budget_exhaustion_stops_rtl_dispatch_and_keeps_ranges(self):
        from task_dispatch_budget import TaskBudgetExhausted
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "a" * 64) for i in range(20))
        task = TaskRequest("TASK-BUDGET", "propose_rtl_links", "IP-FIFO", "snap", "default", refs,
                           external_allowed=True)
        provider = ProviderSpec("ASTRA", "A", frozenset({task.kind}), 1, frozenset({"internal"}),
                                is_local=False, max_concurrent_requests=1)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        state = self.make_state(provider, SimpleNamespace(provider_id="ASTRA", model_id="A", is_local=False))
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap", profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        state.versions = (model,)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_jobs["JOB"] = dict(jobId="JOB", taskId=task.task_id, snapshotId="snap", profileId="default",
            state="queued", completedUnits=0, totalUnits=len(plan.assignments), message="queued", data=None,
            diagnostics=[], _task=task, _plan=plan, _model=model, _finishedAssignments=set(), _cancelRequested=False)
        with patch.object(serve.task_router, "execute_assignment", side_effect=TaskBudgetExhausted()) as execute:
            state._run_rtl_task("JOB")
        job = state.task_jobs["JOB"]
        self.assertEqual(job["state"], "canceled")
        self.assertEqual(set(job["_unprocessedRefs"]), set(refs))
        self.assertLessEqual(execute.call_count, 2)
        self.assertIn("budget exhausted", " ".join(job["diagnostics"]))

    def test_cancel_keeps_later_provider_results_for_resume(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "a" * 64) for i in range(3))
        task = TaskRequest("TASK-DRAIN", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        astra = ProviderSpec("ASTRA", "A", frozenset({task.kind}), 1, frozenset({"internal"}),
                             is_local=False, max_concurrent_requests=1)
        other = replace(astra, provider_id="MODEL-B", model_id="B")
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(task, [astra], external_send_enabled=True)
        plan = replace(plan, assignments=(*plan.assignments[:2],
            replace(plan.assignments[2], provider_id=other.provider_id, model_id=other.model_id)))
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        adapters = {p.provider_id: SimpleNamespace(provider_id=p.provider_id, model_id=p.model_id,
                    is_local=False) for p in (astra, other)}
        state = serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo",
            task_cache=Path(temporary.name) / "jobs.sqlite", task_providers=(astra, other),
            task_adapters=adapters, external_send_enabled=True))
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        state.versions = (model,)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_jobs["JOB"] = dict(jobId="JOB", taskId=task.task_id, snapshotId="snap",
            profileId="default", state="queued", completedUnits=0, totalUnits=3, message="queued",
            data=None, diagnostics=[], _task=task, _plan=plan, _model=model,
            _finishedAssignments=set(), _cancelRequested=False)
        later, release = Event(), Event()
        def execute(_model, _task, _plan, assignment, *args, **kwargs):
            if assignment.provider_id == "MODEL-B":
                later.set()
            elif assignment.slices[0].range_id == "RANGE-0":
                if not release.wait(5):
                    raise TimeoutError("test did not release first assignment")
            return {"proposals": [], "unresolved": [], "searchedArtifactIds": ["ART-RTL"]}
        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            runner = Thread(target=state._run_rtl_task, args=("JOB",))
            runner.start()
            try:
                self.assertTrue(later.wait(3))
                with state.task_lock:
                    state.task_jobs["JOB"]["_cancelRequested"] = True
            finally:
                release.set()
                runner.join(5)
        self.assertFalse(runner.is_alive())
        job = state.task_jobs["JOB"]
        self.assertEqual(job["state"], "canceled")
        self.assertEqual(job["_finishedAssignments"], {0, 2})
        self.assertEqual([r.range_id for r in job["_unprocessedRefs"]], ["RANGE-1"])

    def test_rtl_other_provider_runs_when_astra_slot_is_busy(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "a" * 64) for i in range(51))
        task = TaskRequest("TASK-FAIR", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        astra = ProviderSpec("ASTRA", "A", frozenset({task.kind}), 1, frozenset({"internal"}),
                             is_local=False, max_concurrent_requests=1)
        other = ProviderSpec("MODEL-B", "B", astra.capabilities, 1, astra.allowed_sensitivity,
                             is_local=False, max_concurrent_requests=1)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [astra], external_send_enabled=True)
        assignments = list(plan.assignments)
        assignments[-1] = replace(assignments[-1], provider_id=other.provider_id, model_id=other.model_id)
        plan = replace(plan, assignments=tuple(assignments))
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        adapters = {p.provider_id: SimpleNamespace(provider_id=p.provider_id, model_id=p.model_id,
                    is_local=False) for p in (astra, other)}
        state = serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo",
            task_cache=Path(temporary.name) / "jobs.sqlite", task_providers=(astra, other),
            task_adapters=adapters, external_send_enabled=True))
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        state.versions = (model,)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_jobs["JOB-FAIR"] = dict(jobId="JOB-FAIR", taskId=task.task_id, snapshotId="snap",
            profileId="default", state="queued", completedUnits=0, totalUnits=51, message="queued",
            data=None, diagnostics=[], _task=task, _plan=plan, _model=model,
            _finishedAssignments=set(), _cancelRequested=False)
        other_started = Event()
        def execute(_model, _task, _plan, assignment, _reader, _adapter, **kwargs):
            if assignment.provider_id == "MODEL-B":
                other_started.set()
            elif assignment.slices[0].range_id == "RANGE-0":
                if not other_started.wait(3):
                    raise TimeoutError("secondary provider was starved")
            return {"proposals": [], "unresolved": [], "searchedArtifactIds": ["ART-RTL"]}
        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            state._run_rtl_task("JOB-FAIR")
        self.assertTrue(other_started.is_set())
        self.assertEqual(state.task_jobs["JOB-FAIR"]["completedUnits"], 51)
        self.assertEqual(state.task_jobs["JOB-FAIR"]["state"], "completed")

    def test_rtl_uses_configured_provider_concurrency(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "a" * 64) for i in range(4))
        task = TaskRequest("TASK-FOUR", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}), 1,
                                frozenset({"internal"}), is_local=False, max_concurrent_requests=4)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        state = self.make_state(provider, SimpleNamespace(provider_id="ASTRA", model_id="Astra", is_local=False))
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_jobs["JOB"] = dict(jobId="JOB", taskId=task.task_id, snapshotId="snap",
            profileId="default", state="queued", completedUnits=0, totalUnits=4,
            message="queued", data=None, diagnostics=[], _task=task, _plan=plan,
            _model=SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                   profile="default", sources={}, root=ROOT / "examples/sync_fifo"), _finishedAssignments=set(), _cancelRequested=False)
        state.versions = (state.task_jobs["JOB"]["_model"],)
        all_started, release, lock = Event(), Event(), Lock()
        count = 0

        def execute(*args, **kwargs):
            nonlocal count
            with lock:
                count += 1
                if count == 4:
                    all_started.set()
            if not release.wait(5):
                raise TimeoutError("test did not release provider")
            return {"proposals": [], "unresolved": [], "searchedArtifactIds": ["ART-RTL"]}

        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            runner = Thread(target=state._run_rtl_task, args=("JOB",))
            runner.start()
            try:
                self.assertTrue(all_started.wait(3))
            finally:
                release.set()
                runner.join(5)
        self.assertFalse(runner.is_alive())
        self.assertEqual(state.task_jobs["JOB"]["state"], "completed")

    def test_all_task_execution_rejects_published_snapshot_change(self):
        provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}), 1024,
                                frozenset({"internal"}), is_local=True)
        state = self.make_state(provider, SimpleNamespace(provider_id="ASTRA", model_id="Astra", is_local=True))
        task = SimpleNamespace(snapshot_id="old")
        entry = (object(), task, object())
        state.task_plans["TASK-ONE"] = entry
        state.versions = (SimpleNamespace(snapshot_id="old"),)
        self.assertIs(state._current_task_plan_locked("TASK-ONE", "old"), entry)
        state.versions = (SimpleNamespace(snapshot_id="new"),)
        for execute in (state.execute_rtl_task, state.execute_pattern_task,
                        state.execute_requirement_task, state.execute_checkpoint_links,
                        state.execute_conflict_review, state.execute_change_impact):
            with self.subTest(execute=execute.__name__), self.assertRaises(serve.Changed):
                execute({"taskId": "TASK-ONE", "snapshotId": "old"})
        self.assertFalse(state.task_jobs)
        self.assertIn("TASK-ONE", state.task_plans)

    def test_provider_dispatch_rechecks_snapshot_after_materialization(self):
        from unittest.mock import Mock
        provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}), 1024,
                                frozenset({"internal"}), is_local=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id="Astra", is_local=True, generate=Mock())
        state = self.make_state(provider, adapter)
        state.versions = (SimpleNamespace(snapshot_id="old"),)
        guarded = state._snapshot_task_adapter("ASTRA", "old")
        self.assertEqual(guarded.provider_id, "ASTRA")
        task = SimpleNamespace(task_id="TASK-ONE", snapshot_id="old", profile_id="default")
        guarded.generate(task, "context")
        adapter.generate.assert_called_once()
        adapter.generate.reset_mock()
        state.versions = (SimpleNamespace(snapshot_id="new"),)
        with self.assertRaises(serve.Changed):
            guarded.generate(task, "context")
        adapter.generate.assert_not_called()

    def test_rtl_plan_job_cancels_without_publishing(self):
        provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}), 1024,
                                frozenset({"internal"}), is_local=True)
        state = self.make_state(provider, SimpleNamespace(provider_id="ASTRA", model_id="Astra", is_local=True))
        started = Event()
        def plan(_body, *, cancel_event):
            started.set()
            if not cancel_event.wait(2):
                raise RuntimeError("cancellation was not received")
            raise serve.source_index.IndexCancelled("canceled")
        with patch.object(state, "plan_rtl_task", side_effect=plan):
            job = state.start_rtl_plan({"snapshotId": "snap"})
            self.assertTrue(started.wait(2))
            with self.assertRaises(serve.Changed):
                state.rtl_plan_job(job["jobId"], "other")
            state.rtl_plan_job(job["jobId"], "snap", cancel=True)
            import time
            deadline = time.monotonic() + 2
            while state.rtl_plan_job(job["jobId"], "snap")["state"] == "running" and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(state.rtl_plan_job(job["jobId"], "snap")["state"], "canceled")
            self.assertFalse(state.task_plans)

    def test_chunked_plan_roundtrip_and_corruption(self):
        refs = tuple(ContextSlice("ART-RTL", f"RTL-{i}", i, i + 1, "a" * 64) for i in range(100))
        task = TaskRequest("TASK-CHUNK", "propose_rtl_links", "IP-FIFO", "snap", "default", refs)
        provider = ProviderSpec("ASTRA", "Astra", frozenset({task.kind}), 10,
                                frozenset({"internal"}), is_local=True)
        plan = TaskRouter(envelope_reserve=0).plan(task, [provider])
        data = {"status": "canceled", "unprocessedRanges": [{"artifactId": r.artifact_id,
            "rangeId": r.range_id, "startByte": r.start_byte, "endByte": r.end_byte,
            "digest": r.digest} for r in refs[::2]]}
        packed, indices = serve._pack_checkpoint_data(data, task)
        self.assertNotIn("unprocessedRanges", packed)
        self.assertEqual(serve._unpack_checkpoint_data(packed, indices, task), data)
        with self.assertRaises(ValueError):
            serve._unpack_checkpoint_data(packed, [-1], task)
        with sqlite3.connect(":memory:") as db, patch.object(serve, "PLAN_CHUNK_BYTES", 256):
            db.execute("CREATE TABLE rtl_job_plan_chunks (job_id TEXT, ordinal INTEGER, payload BLOB, PRIMARY KEY(job_id,ordinal))")
            descriptor = serve.json.loads(serve._store_chunked_plan(db, "JOB-CHUNK", task, plan))
            self.assertGreater(descriptor["chunks"], 1)
            restored_task, restored_plan = serve._deserialize_task_plan(serve._load_chunked_plan(db, "JOB-CHUNK", descriptor))
            self.assertEqual(restored_task.digest, task.digest)
            self.assertEqual(restored_plan, plan)
            db.execute("DELETE FROM rtl_job_plan_chunks WHERE job_id=? AND ordinal=1", ("JOB-CHUNK",))
            with self.assertRaises(ValueError):
                serve._load_chunked_plan(db, "JOB-CHUNK", descriptor)

    def make_state(self, provider, adapter):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo",
            task_cache=Path(temporary.name) / "task-jobs.sqlite", task_providers=(provider,),
            task_adapters={provider.provider_id: adapter}, external_send_enabled=True))

    def test_rtl_refills_idle_worker_and_keeps_range_order(self):
        self.check_rolling_queue(fail_third=False)

    def test_rtl_failed_range_remains_unprocessed_without_leaking_provider_error(self):
        self.check_rolling_queue(fail_third=True)

    def test_many_rtl_failures_keep_all_ranges_with_bounded_diagnostics(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "a" * 64) for i in range(105))
        task = TaskRequest("TASK-FAILURES", "propose_rtl_links", "IP-FIFO", "snap", "default", refs,
                           external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        state = self.make_state(provider, adapter)
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap", profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        state.versions = (model,)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_jobs["JOB-FAILURES"] = dict(jobId="JOB-FAILURES", taskId=task.task_id,
            snapshotId="snap", profileId="default", state="queued", completedUnits=0,
            totalUnits=len(plan.assignments), message="queued", data=None, diagnostics=[],
            _task=task, _plan=plan, _model=model, _finishedAssignments=set(), _cancelRequested=False)
        with patch.object(serve.task_router, "execute_assignment", side_effect=RuntimeError("private")):
            state._run_rtl_task("JOB-FAILURES")
        job = state.task_jobs["JOB-FAILURES"]
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["data"]["status"], "incomplete_search")
        self.assertEqual(job["_unprocessedRefs"], refs)
        self.assertEqual(len(job["diagnostics"]), 101)
        self.assertIn("5 additional assignments", job["diagnostics"][-1])

    def check_rolling_queue(self, fail_third):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{index}", index, index + 1, "a" * 64)
                     for index in range(4))
        task = TaskRequest("TASK-PARALLEL", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        self.assertEqual(len(plan.assignments), 4)

        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        state = self.make_state(provider, adapter)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_jobs["JOB-PARALLEL"] = {
            "jobId": "JOB-PARALLEL", "taskId": task.task_id, "snapshotId": task.snapshot_id,
            "profileId": task.profile_id,
            "state": "queued", "completedUnits": 0, "totalUnits": 4,
            "message": "queued", "data": None, "diagnostics": []}
        third_started = Event()
        second_batch_started, release_second_batch = Event(), Event()
        lock = Lock()
        active = maximum = calls = 0

        def execute(_model, _task, _plan, assignment, _reader, _adapter, **_kwargs):
            nonlocal active, maximum, calls
            with lock:
                active += 1
                calls += 1
                maximum = max(maximum, active)
            try:
                range_id = assignment.slices[0].range_id
                if range_id.endswith("0"):
                    # Range 1 must free its worker for range 2 while 0 is blocked.
                    if not third_started.wait(timeout=2):
                        raise TimeoutError("provider queue stalled behind the first range")
                if range_id.endswith(("2", "3")):
                    if range_id.endswith("2"):
                        third_started.set()
                    else:
                        second_batch_started.set()
                    if not release_second_batch.wait(timeout=2):
                        raise TimeoutError("test did not release the second provider batch")
                if fail_third and range_id.endswith("2"):
                    raise RuntimeError("private provider detail")
                return {"proposals": [{"id": "CAND-" + range_id}],
                        "unresolved": [], "searchedArtifactIds": ["ART-RTL"]}
            finally:
                with lock:
                    active -= 1

        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id=task.snapshot_id,
                                profile=task.profile_id, sources={}, root=ROOT / "examples/sync_fifo")
        state.versions = (model,)
        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            state.task_jobs["JOB-PARALLEL"].update(_task=task, _plan=plan, _model=model,
                _finishedAssignments=set(), _cancelRequested=False)
            runner = Thread(target=state._run_rtl_task, args=("JOB-PARALLEL",))
            runner.start()
            try:
                self.assertTrue(second_batch_started.wait(timeout=2))
                partial = state.task_job("JOB-PARALLEL", task.snapshot_id)
                self.assertEqual(partial["state"], "running")
                self.assertEqual(partial["completedUnits"], 2)
                self.assertEqual(partial["data"]["status"], "in_progress")
                self.assertEqual([item["id"] for item in partial["data"]["proposals"]],
                                 ["CAND-RANGE-0", "CAND-RANGE-1"])
                self.assertEqual([item["rangeId"] for item in partial["data"]["unprocessedRanges"]],
                                 ["RANGE-2", "RANGE-3"])
            finally:
                release_second_batch.set()
                runner.join(timeout=3)
            self.assertFalse(runner.is_alive())

        job = state.task_jobs["JOB-PARALLEL"]
        self.assertEqual(job["state"], "completed")
        expected = [0, 1, 3] if fail_third else [0, 1, 2, 3]
        self.assertEqual(job["completedUnits"], len(expected))
        self.assertEqual(job["data"]["status"], "incomplete_search" if fail_third else "proposed")
        self.assertEqual([item["id"] for item in job["data"]["proposals"]],
                         [f"CAND-RANGE-{index}" for index in expected])
        public = state._public_task_job(job)
        self.assertEqual([item["rangeId"] for item in public["data"]["unprocessedRanges"]],
                         ["RANGE-2"] if fail_third else [])
        self.assertNotIn("private provider detail", str(job["data"]))
        self.assertEqual(job["data"]["searchedArtifactIds"], ["ART-RTL"])
        self.assertEqual(calls, 4)
        self.assertEqual(maximum, 2)
        if fail_third:
            retried = []
            def retry(_model, _task, _plan, assignment, _reader, _adapter, **_kwargs):
                range_id = assignment.slices[0].range_id
                retried.append(range_id)
                return {"proposals": [{"id": "CAND-" + range_id}], "unresolved": [],
                        "searchedArtifactIds": ["ART-RTL"]}
            with patch.object(serve.task_router, "execute_assignment", side_effect=retry):
                state.resume_rtl_job("JOB-PARALLEL", task.snapshot_id)
                deadline = __import__('time').monotonic() + 3
                while state.task_job("JOB-PARALLEL", task.snapshot_id)["state"] in {"queued", "running"}:
                    if __import__('time').monotonic() > deadline:
                        self.fail('retry did not finish')
                    __import__('time').sleep(.01)
            self.assertEqual(retried, ["RANGE-2"])
            self.assertEqual(job["data"]["status"], "proposed")
            self.assertEqual(job["completedUnits"], 4)
            self.assertCountEqual([p["id"] for p in job["data"]["proposals"]],
                                  [f"CAND-RANGE-{i}" for i in range(4)])
            with self.assertRaises(ValueError):
                state.resume_rtl_job("JOB-PARALLEL", task.snapshot_id)

    def test_cancel_checkpoints_completed_batches_and_resume_skips_them(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{index}", index, index + 1, "b" * 64)
                     for index in range(6))
        task = TaskRequest("TASK-CANCEL", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        state = self.make_state(provider, adapter)
        state.versions = (SimpleNamespace(snapshot_id="snap"),)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        state.task_jobs["JOB-RESUME"] = {"jobId": "JOB-RESUME", "taskId": task.task_id,
            "snapshotId": "snap", "profileId": "default", "state": "queued", "completedUnits": 0,
            "totalUnits": 6, "message": "queued", "data": None, "diagnostics": [],
            "_task": task, "_plan": plan, "_model": model, "_finishedAssignments": set(),
            "_cancelRequested": False}
        second_batch_started, release_second_batch = Event(), Event()
        calls, lock = [], Lock()

        def execute(_model, _task, _plan, assignment, _reader, _adapter, **_kwargs):
            index = int(assignment.slices[0].range_id.rsplit("-", 1)[1])
            with lock:
                calls.append(index)
                # Both ranges of the second batch run on their own threads in either order. Change
                # the snapshot only after both have started, or the later one is (correctly) refused.
                if {2, 3} <= set(calls):
                    second_batch_started.set()
            if index >= 2:
                if not release_second_batch.wait(timeout=2):
                    raise TimeoutError("test did not release the second provider batch")
            return {"proposals": [{"id": f"CAND-{index}"}], "unresolved": [],
                    "searchedArtifactIds": ["ART-RTL"]}

        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            runner = Thread(target=state._run_rtl_task, args=("JOB-RESUME",))
            runner.start()
            try:
                self.assertTrue(second_batch_started.wait(timeout=2))
                state.cancel_rtl_job("JOB-RESUME", "snap")
            finally:
                release_second_batch.set()
                runner.join(timeout=3)
            self.assertFalse(runner.is_alive())
            job = state.task_jobs["JOB-RESUME"]
            self.assertEqual(job["state"], "canceled")
            self.assertEqual(job["_finishedAssignments"], {0, 1, 2, 3})
            self.assertEqual([item["id"] for item in job["data"]["proposals"]],
                             ["CAND-0", "CAND-1", "CAND-2", "CAND-3"])
            resumed = state.resume_rtl_job("JOB-RESUME", "snap")
            self.assertIn(resumed["state"], {"queued", "running"})
            deadline = __import__("time").monotonic() + 3
            while state.task_job("JOB-RESUME", "snap")["state"] not in {"completed", "failed"}:
                if __import__("time").monotonic() > deadline:
                    self.fail("resumed job did not complete")
                __import__("time").sleep(0.01)
        job = state.task_jobs["JOB-RESUME"]
        self.assertEqual(job["state"], "completed")
        self.assertEqual([item["id"] for item in job["data"]["proposals"]],
                         ["CAND-0", "CAND-1", "CAND-2", "CAND-3", "CAND-4", "CAND-5"])
        self.assertEqual(calls.count(0), 1)
        self.assertEqual(calls.count(1), 1)

    def test_partial_rtl_retry_after_restart_skips_completed_assignments(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "c" * 64) for i in range(2))
        task = TaskRequest("TASK-PARTIAL", "propose_rtl_links", "IP-FIFO", "snap", "default", refs,
                           external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        with TemporaryDirectory() as temporary:
            server = SimpleNamespace(project=ROOT / "examples/sync_fifo", task_cache=Path(temporary) / "jobs.sqlite",
                task_providers=(provider,), task_adapters={"ASTRA": adapter}, external_send_enabled=True)
            first = serve.State(server)
            first.rtl_results.put("JOB-PARTIAL", [(0, {"proposals": [{"id": "CAND-0"}], "unresolved": []})])
            first.task_jobs["JOB-PARTIAL"] = dict(jobId="JOB-PARTIAL", taskId=task.task_id,
                snapshotId="snap", profileId="default", state="completed", completedUnits=1, totalUnits=2,
                message="partial", data={"status": "incomplete_search", "resultStoreVersion": 1,
                    "proposals": [{"id": "CAND-0"}], "unresolved": [], "searchedArtifactIds": []},
                diagnostics=[], _task=task, _plan=plan, _model=model, _finishedAssignments={0}, _cancelRequested=False)
            with first.task_lock:
                first._persist_rtl_job_locked(first.task_jobs["JOB-PARTIAL"])
            restarted = serve.State(server)
            restarted.versions = (model,)
            restarted._attach_task_models(model)
            calls = []
            def execute(_model, _task, _plan, assignment, _reader, _adapter, **_kwargs):
                calls.append(assignment.slices[0].range_id)
                return {"proposals": [{"id": "CAND-1"}], "unresolved": [], "searchedArtifactIds": []}
            with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
                restarted.resume_rtl_job("JOB-PARTIAL", "snap")
                deadline = __import__('time').monotonic() + 3
                while restarted.task_job("JOB-PARTIAL", "snap")["state"] in {"queued", "running"}:
                    if __import__('time').monotonic() > deadline:
                        self.fail('restored retry did not finish')
                    __import__('time').sleep(.01)
            self.assertEqual(calls, ["RANGE-1"])
            self.assertEqual(restarted.task_job("JOB-PARTIAL", "snap")["completedUnits"], 2)
            self.assertEqual(restarted.rtl_results.count("JOB-PARTIAL", "proposals"), 2)

    def test_canceled_rtl_checkpoint_restores_after_state_restart(self):
        ref = ContextSlice("ART-RTL", "RANGE-0", 0, 1, "c" * 64)
        task = TaskRequest("TASK-DURABLE", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           (ref,), external_allowed=True, preamble=b"bounded spec context")
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1024, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        with TemporaryDirectory() as temporary:
            cache = Path(temporary) / "task-jobs.sqlite"
            first = serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo", task_cache=cache,
                task_providers=(provider,), task_adapters={"ASTRA": adapter}, external_send_enabled=True))
            first.task_jobs["JOB-DURABLE"] = {"jobId": "JOB-DURABLE", "taskId": task.task_id,
                "snapshotId": "snap", "profileId": "default", "state": "canceled",
                "completedUnits": 0, "totalUnits": 1, "message": "canceled", "data": None,
                "diagnostics": [], "_task": task, "_plan": plan, "_model": model,
                "_finishedAssignments": set(), "_cancelRequested": False}
            with first.task_lock:
                first._persist_rtl_job_locked(first.task_jobs["JOB-DURABLE"])

            # A checkpoint summary must not relabel a different persisted plan.
            import json
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(cache)) as db, db:
                original = db.execute("SELECT payload FROM rtl_jobs WHERE job_id=?", ("JOB-DURABLE",)).fetchone()[0]
                tampered = json.loads(original)
                tampered["identity"]["snapshotId"] = "other-snapshot"
                db.execute("UPDATE rtl_jobs SET payload=? WHERE job_id=?", (json.dumps(tampered), "JOB-DURABLE"))
            self.assertIsNone(first._restore_one_job("JOB-DURABLE"))
            with closing(sqlite3.connect(cache)) as db, db:
                db.execute("UPDATE rtl_jobs SET payload=? WHERE job_id=?", (original, "JOB-DURABLE"))

            restarted = serve.State(SimpleNamespace(project=ROOT / "examples/sync_fifo", task_cache=cache,
                task_providers=(provider,), task_adapters={"ASTRA": adapter}, external_send_enabled=True))
            restarted.versions = (SimpleNamespace(snapshot_id="snap"),)
            restarted._attach_task_models(model)
            recovered = restarted.task_job("JOB-DURABLE", "snap")
            self.assertEqual(recovered["state"], "canceled")
            self.assertEqual(restarted.task_jobs["JOB-DURABLE"]["_task"].preamble, b"bounded spec context")
            self.assertEqual(restarted.task_jobs["JOB-DURABLE"]["_plan"].task_digest, task.digest)
            adapter.model_id = "different-model"
            try:
                with self.assertRaises(serve.Changed):
                    restarted.resume_rtl_job("JOB-DURABLE", "snap")
                self.assertEqual(restarted.task_jobs["JOB-DURABLE"]["state"], "canceled")
            finally:
                adapter.model_id = provider.model_id
            with patch.object(serve.task_router, "execute_assignment", return_value={
                    "proposals": [{"id": "CAND-DURABLE"}], "unresolved": [],
                    "searchedArtifactIds": ["ART-RTL"]}):
                restarted.resume_rtl_job("JOB-DURABLE", "snap")
                deadline = __import__("time").monotonic() + 3
                while restarted.task_job("JOB-DURABLE", "snap")["state"] not in {"completed", "failed"}:
                    if __import__("time").monotonic() > deadline:
                        self.fail("restored task did not complete")
                    __import__("time").sleep(0.01)
            self.assertEqual(restarted.task_jobs["JOB-DURABLE"]["state"], "completed")
            self.assertEqual(restarted.task_jobs["JOB-DURABLE"]["data"]["proposals"],
                             [{"id": "CAND-DURABLE"}])

    def test_snapshot_change_stops_running_job_at_next_batch(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{index}", index, index + 1, "d" * 64)
                     for index in range(6))
        task = TaskRequest("TASK-STALE", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        state = self.make_state(provider, adapter)
        state.versions = (SimpleNamespace(snapshot_id="snap"),)
        self.assertTrue(state.task_slots.acquire(blocking=False))
        model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                profile="default", sources={}, root=ROOT / "examples/sync_fifo")
        state.task_jobs["JOB-STALE"] = {"jobId": "JOB-STALE", "taskId": task.task_id,
            "snapshotId": "snap", "profileId": "default", "state": "queued", "completedUnits": 0,
            "totalUnits": 6, "message": "queued", "data": None, "diagnostics": [],
            "_task": task, "_plan": plan, "_model": model, "_finishedAssignments": set(),
            "_cancelRequested": False}
        second_batch_started, release_second_batch = Event(), Event()
        calls, lock = [], Lock()

        def execute(_model, _task, _plan, assignment, _reader, _adapter, **_kwargs):
            index = int(assignment.slices[0].range_id.rsplit("-", 1)[1])
            with lock:
                calls.append(index)
                # Both ranges of the second batch run on their own threads in either order. Change
                # the snapshot only after both have started, or the later one is (correctly) refused.
                if {2, 3} <= set(calls):
                    second_batch_started.set()
            if index >= 2:
                if not release_second_batch.wait(timeout=2):
                    raise TimeoutError("test did not release stale provider batch")
            return {"proposals": [{"id": f"CAND-{index}"}], "unresolved": [],
                    "searchedArtifactIds": ["ART-RTL"]}

        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            runner = Thread(target=state._run_rtl_task, args=("JOB-STALE",))
            runner.start()
            try:
                self.assertTrue(second_batch_started.wait(timeout=2))
                state.versions = (SimpleNamespace(snapshot_id="new-snapshot"),)
                self.assertEqual(state.task_job("JOB-STALE", "snap")["state"], "stale")
            finally:
                release_second_batch.set()
                runner.join(timeout=3)
            self.assertFalse(runner.is_alive())
        self.assertEqual(state.task_jobs["JOB-STALE"]["state"], "stale")
        self.assertEqual(sorted(calls), [0, 1, 2, 3])
        self.assertEqual([item["id"] for item in state.task_jobs["JOB-STALE"]["data"]["proposals"]],
                         ["CAND-0", "CAND-1", "CAND-2", "CAND-3"])


if __name__ == "__main__":
    unittest.main()
