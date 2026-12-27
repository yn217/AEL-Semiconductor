import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import serve
from task_router import ContextSlice, ProviderSpec, TaskRequest, TaskRouter
from rtl_result_store import RtlResultStore


class RtlResultStoreTests(unittest.TestCase):
    def test_replace_page_and_discard(self):
        with TemporaryDirectory() as directory:
            store = RtlResultStore(Path(directory) / "results.sqlite")
            result = {"proposals": [{"id": "A"}, {"id": "B"}], "unresolved": []}
            store.put("JOB", [(0, result), (1, result)])
            store.put("JOB", [(0, {"proposals": [{"id": "C"}], "unresolved": []})])
            self.assertEqual(store.page("JOB", "proposals", 1, 2)["items"], result["proposals"])
            store.discard_uncheckpointed("JOB", {0})
            self.assertEqual(store.page("JOB", "proposals", 0, 20)["items"], [{"id": "C"}])
            with self.assertRaises(ValueError):
                store.page("JOB", "proposals", 0, 101)

    def test_cursor_pages_across_assignments_and_binds_kind_and_job(self):
        with TemporaryDirectory() as directory:
            store = RtlResultStore(Path(directory) / "results.sqlite")
            store.put("JOB", [(i, {"proposals": [{"id": str(i)}, {"id": str(i) + "b"}],
                                  "unresolved": []}) for i in range(4)])
            first = store.page("JOB", "proposals", 0, 3)
            second = store.page("JOB", "proposals", 3, 3, first["nextCursor"])
            last = store.page("JOB", "proposals", 6, 3, second["nextCursor"])
            self.assertEqual(first["items"] + second["items"] + last["items"],
                             store.page("JOB", "proposals", 0, 20)["items"])
            self.assertIsNone(last["nextCursor"])
            for job, kind in [("OTHER", "proposals"), ("JOB", "unresolved")]:
                with self.assertRaises(ValueError):
                    store.page(job, kind, 3, 3, first["nextCursor"])
            self.assertEqual(store.count("JOB", "proposals"), 8)
            store.put("JOB", [(0, {"proposals": [], "unresolved": []})])
            self.assertEqual(store.count("JOB", "proposals"), 6)

    def test_large_job_finishes_beyond_preview_limit(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, "a" * 64) for i in range(503))
        task = TaskRequest("TASK-LARGE", "propose_rtl_links", "IP-FIFO", "snap", "default",
                           refs, external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                1, frozenset({"internal"}), is_local=False)
        plan = TaskRouter(large_context_threshold=1, envelope_reserve=0).plan(
            task, [provider], external_send_enabled=True)
        adapter = SimpleNamespace(provider_id="ASTRA", model_id=provider.model_id, is_local=False)
        with TemporaryDirectory() as directory:
            state = serve.State(SimpleNamespace(project=serve.Path(__file__).resolve().parents[2] / "examples/sync_fifo",
                task_cache=Path(directory) / "jobs.sqlite", task_providers=(provider,),
                task_adapters={"ASTRA": adapter}, external_send_enabled=True))
            model = SimpleNamespace(config={"projectId": task.project_id}, snapshot_id="snap",
                                    profile="default", sources={})
            state.versions = (model,)
            state.task_jobs["JOB-LARGE"] = dict(jobId="JOB-LARGE", taskId=task.task_id,
                snapshotId="snap", profileId="default", state="queued", completedUnits=0,
                totalUnits=len(plan.assignments), message="queued", data=None, diagnostics=[],
                _task=task, _plan=plan, _model=model, _finishedAssignments=set(), _cancelRequested=False)
            def execute(_model, _task, _plan, assignment, *_args, **_kwargs):
                index = assignment.slices[0].range_id.split("-")[-1]
                return {"proposals": [{"id": f"CAND-{index}"}], "unresolved": [],
                        "searchedArtifactIds": ["ART-RTL"]}
            self.assertTrue(state.task_slots.acquire(blocking=False))
            with patch.object(serve.task_router, "execute_assignment", side_effect=execute):
                state._run_rtl_task("JOB-LARGE")
            job = state.task_jobs["JOB-LARGE"]
            self.assertEqual(job["state"], "completed")
            self.assertEqual(job["completedUnits"], len(plan.assignments))
            self.assertEqual(len(job["data"]["proposals"]), 500)
            page = state.rtl_results.page("JOB-LARGE", "proposals", 500, 20)
            self.assertEqual(page["total"], 503)
            self.assertEqual(len(page["items"]), 3)


if __name__ == "__main__":
    unittest.main()
