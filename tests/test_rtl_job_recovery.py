"""EXT-140 evidence: RTL candidate job resume with a fake provider and a temporary DB."""
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import serve
from task_router import ContextSlice, ProviderSpec, TaskRequest, TaskRouter

COUNT = 4


def fixture():
    refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "e" * 64) for i in range(COUNT))
    task = TaskRequest("TASK-REC", "propose_rtl_links", "IP-FIFO", "snap", "default", refs, external_allowed=True)
    provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}), 1,
                            frozenset({"internal"}), is_local=False)
    plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(task, [provider], external_send_enabled=True)
    adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
    model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap", profile="default", sources={})
    return task, provider, plan, adapter, model


def new_state(cache, provider, adapter, snapshot="snap"):
    server = SimpleNamespace(project=ROOT / "examples/sync_fifo", task_cache=cache,
        task_providers=(provider,), task_adapters={"ASTRA": adapter}, external_send_enabled=True)
    state = serve.State(server)
    state.versions = (SimpleNamespace(snapshot_id=snapshot),)
    return state


def rid(assignment):
    return int(assignment.slices[0].range_id.rsplit("-", 1)[1])


def wait_done(state, snapshot="snap"):
    end = time.monotonic() + 5
    while state.task_job("JOB-REC", snapshot)["state"] in {"queued", "running"}:
        assert time.monotonic() < end, "job did not finish"
        time.sleep(0.01)


def crash_during_run(directory, checkpoint_every_batch):
    """Run until the last range is in flight, then copy the DB as a killed process would leave it."""
    task, provider, plan, adapter, model = fixture()
    cache, crashed = directory / "live.sqlite", directory / "crashed.sqlite"
    state = new_state(cache, provider, adapter)
    state.task_jobs["JOB-REC"] = dict(jobId="JOB-REC", taskId=task.task_id, snapshotId="snap", profileId="default",
        state="queued", completedUnits=0, totalUnits=COUNT, message="q", data=None, diagnostics=[],
        _task=task, _plan=plan, _model=model, _finishedAssignments=set(), _cancelRequested=False)
    state.task_slots.acquire()
    with state.task_lock:
        state._persist_rtl_job_locked(state.task_jobs["JOB-REC"])
    blocked, release, first_calls = Event(), Event(), []

    def execute(_m, _t, _p, assignment, _r, _a, **_k):
        index = rid(assignment)
        first_calls.append(index)
        if index == COUNT - 1:
            blocked.set()
            release.wait(5)
        return {"proposals": [{"id": f"CAND-{index}"}], "unresolved": [], "searchedArtifactIds": ["ART-RTL"]}

    due = (lambda *_: True) if checkpoint_every_batch else serve.rtl_checkpoint_due
    with patch.object(serve, "rtl_checkpoint_due", due), \
            patch.object(serve.task_router, "execute_assignment", side_effect=execute):
        runner = Thread(target=state._run_rtl_task, args=("JOB-REC",))
        runner.start()
        assert blocked.wait(5)
        copyfile(cache, crashed)
        release.set()
        runner.join(5)
    return crashed, first_calls


class RtlJobRecovery(unittest.TestCase):
    def resume(self, crashed, snapshot="snap"):
        _t, provider, _p, adapter, model = fixture()
        state = new_state(crashed, provider, adapter, snapshot)
        state._attach_task_models(model if snapshot == "snap" else SimpleNamespace(snapshot_id=snapshot))
        return state

    def run_resume(self, state, snapshot="snap"):
        calls = []

        def execute(_m, _t, _p, assignment, _r, _a, **_k):
            calls.append(rid(assignment))
            return {"proposals": [{"id": f"CAND-{rid(assignment)}"}], "unresolved": [], "searchedArtifactIds": []}
        with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
            state.resume_rtl_job("JOB-REC", snapshot)
            wait_done(state, snapshot)
        return calls

    def test_same_version_resume_after_midrun_stop_runs_only_the_remainder(self):
        with TemporaryDirectory() as tmp:
            crashed, first_calls = crash_during_run(Path(tmp), True)
            # Assignments of one batch run on several threads, so only the set is fixed, not the order.
            self.assertEqual(sorted(first_calls), list(range(COUNT)))
            state = self.resume(crashed)
            self.assertEqual(state.task_job("JOB-REC", "snap")["state"], "canceled")
            calls = self.run_resume(state)
            self.assertIn(COUNT - 1, calls)
            self.assertFalse({0, 1} & set(calls), "checkpointed assignments must not be re-requested")
            self.assertEqual(len(calls), len(set(calls)))
            job = state.task_jobs["JOB-REC"]
            self.assertEqual(job["state"], "completed")
            self.assertEqual([c["id"] for c in job["data"]["proposals"]], [f"CAND-{i}" for i in range(COUNT)])

    def test_unflushed_checkpoint_replays_assignments_at_least_once(self):
        # Boundary: results finished in memory but not yet checkpointed (batched writes)
        # are re-requested after a crash. Candidates are still kept once.
        with TemporaryDirectory() as tmp:
            crashed, _ = crash_during_run(Path(tmp), False)
            state = self.resume(crashed)
            calls = self.run_resume(state)
            self.assertIn(COUNT - 1, calls)
            self.assertEqual(len(calls), len(set(calls)))
            ids = [c["id"] for c in state.task_jobs["JOB-REC"]["data"]["proposals"]]
            self.assertEqual(ids, [f"CAND-{i}" for i in range(COUNT)])
            self.assertEqual(len(ids), len(set(ids)))

    def test_old_snapshot_checkpoint_is_rejected_without_provider_calls(self):
        with TemporaryDirectory() as tmp:
            crashed, _ = crash_during_run(Path(tmp), True)
            state = self.resume(crashed, snapshot="newer")
            self.assertEqual(state.task_jobs["JOB-REC"]["state"], "stale")
            with patch.object(serve.task_router, "execute_assignment") as execute:
                with self.assertRaises((serve.Changed, ValueError)):
                    state.resume_rtl_job("JOB-REC", "snap")
                with self.assertRaises((serve.Changed, ValueError)):
                    state.resume_rtl_job("JOB-REC", "newer")
            execute.assert_not_called()

    def test_changed_provider_model_is_rejected(self):
        with TemporaryDirectory() as tmp:
            crashed, _ = crash_during_run(Path(tmp), True)
            state = self.resume(crashed)
            state.task_adapters["ASTRA"].model_id = "other-model"
            with patch.object(serve.task_router, "execute_assignment") as execute:
                with self.assertRaises(serve.Changed):
                    state.resume_rtl_job("JOB-REC", "snap")
            execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
