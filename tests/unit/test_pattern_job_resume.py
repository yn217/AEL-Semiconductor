import json
from dataclasses import replace
from pathlib import Path
import sys
import time
from threading import BoundedSemaphore, Event, Lock, Thread
from types import SimpleNamespace
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from task_router import prepare_pattern_task, TaskRouter, ProviderSpec
from source_index import Changed
import serve


def make(count=160):
    model = SimpleNamespace(config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default",
        records={"REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
            applicability={"profiles": ["default"]}, acceptance=[{"id": "AC-1"}], sourceAnchors=[])},
        by_kind={"VerificationObligation": [dict(id=f"OB-{i:03}", requirementId="REQ-ONE", acceptanceId="AC-1",
            profileId="default", applicability="applicable", viewpoint="FUNCTIONAL", condition="c")
            for i in range(count)]})
    task, ranges = prepare_pattern_task(model, "TASK-ONE", ["REQ-ONE"])
    provider = ProviderSpec("MODEL-B", "local", frozenset({"propose_pattern"}), 500_000, frozenset({"internal"}), is_local=True)
    plan = TaskRouter().plan(task, [provider])
    state = serve.State.__new__(serve.State)
    state.task_dispatch_budget = None  # Isolated fixture without provider dispatch.
    state.task_lock, state.task_slots = Lock(), BoundedSemaphore(1)
    state.task_slots.acquire()
    state.task_jobs = {"JOB": {"jobId": "JOB", "taskId": "TASK-ONE", "snapshotId": "snap", "profileId": "default",
        "state": "queued", "completedUnits": 0, "totalUnits": len(plan.assignments), "message": "q", "data": None,
        "diagnostics": []}}
    state.task_adapters, state.local_adapter_locks = {
        "MODEL-B": SimpleNamespace(provider_id="MODEL-B", model_id="local", is_local=True)}, {}
    state.task_providers = (provider,)
    state.provider_slots = {}
    state.provider_load_lock, state.provider_load = Lock(), {}
    state.external_send_enabled = False
    state.ai_work_policy = None
    state.versions = (SimpleNamespace(snapshot_id="snap"),)
    return state, model, task, plan, ranges


class PatternJobResume(unittest.TestCase):
    def test_ordered_batches_stop_submitting_and_drain_started_work(self):
        stop, started, release = Event(), Event(), Event()
        calls = []
        def execute(index):
            calls.append(index)
            if index == 0:
                started.set()
                if not release.wait(5):
                    raise TimeoutError("test gate")
            return index
        with ThreadPoolExecutor(max_workers=1) as executor:
            batches = serve.ordered_assignment_batches(executor, execute, list(range(100)),
                limit=1, stop_requested=stop.is_set)
            def cancel():
                if started.wait(5):
                    stop.set()
                release.set()
            worker = Thread(target=cancel)
            worker.start()
            try:
                results = [(i, future.result()) for _, batch in batches for i, future in batch]
            finally:
                release.set()
                worker.join(5)
        self.assertEqual(results, [(0, 0)])
        self.assertEqual(calls, [0])

    def test_cancel_while_waiting_for_provider_slot(self):
        state, model, task, plan, ranges = make()
        slot = BoundedSemaphore(1)
        slot.acquire()
        state.local_adapter_locks["MODEL-B"] = slot
        with patch.object(serve.task_router, "execute_pattern_assignment") as provider:
            worker = Thread(target=state._run_pattern_task, args=("JOB", model, task, plan, ranges))
            worker.start()
            try:
                end = time.monotonic() + 5
                while True:
                    with state.provider_load_lock:
                        waiting = state.provider_load.get("MODEL-B", 0)
                    if waiting:
                        break
                    self.assertLess(time.monotonic(), end)
                    time.sleep(0.01)
                state.cancel_pattern_job("JOB", "snap")
                worker.join(3)
                self.assertFalse(worker.is_alive())
                self.assertEqual(state.task_jobs["JOB"]["state"], "canceled")
                self.assertEqual(set(state.task_jobs["JOB"]["_pat"]["finished"]), set())
                provider.assert_not_called()
            finally:
                slot.release()
                worker.join(5)

    def test_resume_rejects_changed_provider_identity_before_dispatch(self):
        for field, value in (("provider_id", "OTHER"), ("model_id", "new-model"), ("is_local", False)):
            with self.subTest(field=field):
                state, model, task, plan, ranges = make()
                state.task_slots.release()
                state.task_jobs["JOB"].update(state="canceled",
                    _pat=state._new_pattern_state(model, task, plan, ranges))
                setattr(state.task_adapters["MODEL-B"], field, value)
                with patch.object(serve.task_router, "execute_pattern_assignment") as provider:
                    with self.assertRaises(Changed):
                        state.resume_pattern_job("JOB", "snap")
                    provider.assert_not_called()
                self.assertEqual(state.task_jobs["JOB"]["state"], "canceled")
                self.assertTrue(state.task_slots.acquire(blocking=False))
                state.task_slots.release()

    def test_cancel_immediately_after_enqueue_before_worker_start(self):
        state, model, task, plan, ranges = make()
        state.task_slots.release()
        state.task_plans = {task.task_id: (model, task, plan, ranges)}
        with patch.object(state, "_current_task_plan_locked", return_value=(model, task, plan, ranges)), \
                patch.object(serve.threading, "Thread") as thread:
            queued = state.execute_pattern_task({"taskId": task.task_id, "snapshotId": task.snapshot_id})
            job_id = queued["jobId"]
            state.cancel_pattern_job(job_id, task.snapshot_id)
            launch = thread.call_args.kwargs
        with patch.object(serve.task_router, "execute_pattern_assignment") as provider:
            launch["target"](*launch["args"])
            provider.assert_not_called()
        self.assertEqual(state.task_jobs[job_id]["state"], "canceled")
        self.assertIn("_pat", state.task_jobs[job_id])

    def test_canceled_is_published_after_worker_cleanup(self):
        state, model, task, plan, ranges = make()
        state.task_jobs["JOB"]["_cancelRequested"] = True
        entered, release = Event(), Event()
        mark_stale = state._mark_task_snapshot_stale

        def delayed_cleanup(job_id, snapshot_id):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("cleanup gate")
            return mark_stale(job_id, snapshot_id)

        with patch.object(state, "_mark_task_snapshot_stale", side_effect=delayed_cleanup):
            worker = Thread(target=state._run_pattern_task, args=("JOB", model, task, plan, ranges))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(state.task_jobs["JOB"]["state"], "running")
                with self.assertRaises(ValueError):
                    state.resume_pattern_job("JOB", "snap")
                self.assertFalse(state.task_slots.acquire(blocking=False))
            finally:
                release.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(state.task_jobs["JOB"]["state"], "canceled")
        self.assertIn("_pat", state.task_jobs["JOB"])
        self.assertTrue(state.task_slots.acquire(blocking=False))
        state.task_slots.release()

    def provider(self, calls, gate=None, fail=()):
        def execute(_m, _t, _p, assignment, reader, _a, **_k):
            context = json.loads(reader(assignment.slices[0]))
            ids = [ob["obligationId"] for r in context["requirements"] for ob in r["obligations"]]
            with Lock():
                calls.append(ids[0])
            if gate and ids[0] in ("OB-050", "OB-100"):
                gate["count"].append(ids[0])
                if len(gate["count"]) == 2:
                    gate["started"].set()
                if not gate["release"].wait(timeout=5):
                    raise TimeoutError("test gate")
            if ids[0] in fail:
                raise RuntimeError("provider down")
            return {"proposals": [{"id": f"CAND-{ids[0]}", "expected": [{"obligationRefs": ids}]}],
                    "unresolved": [], "searchedArtifactIds": ["ART-VERIF-CONTEXT"]}
        return execute

    def wait(self, state, wanted):
        end = time.monotonic() + 5
        while state.task_jobs["JOB"]["state"] not in wanted:
            self.assertLess(time.monotonic(), end, state.task_jobs["JOB"]["state"])
            time.sleep(0.01)

    def test_cancel_keeps_finished_batches_and_resume_runs_only_the_rest_once(self):
        state, model, task, plan, ranges = make()
        # Exercise parallel in-flight requests using a provider configured for
        # concurrency. Local adapters intentionally run one request at a time.
        state.task_providers = (replace(state.task_providers[0], is_local=False, max_concurrent_requests=2),)
        state.task_adapters["MODEL-B"].is_local = False
        state.external_send_enabled = True  # The provider call is mocked below.
        task = replace(task, external_allowed=True)
        plan = replace(plan, assignments=tuple(replace(a, is_local=False) for a in plan.assignments))
        self.assertEqual(len(plan.assignments), 4)
        calls, gate = [], {"started": Event(), "release": Event(), "count": []}
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider(calls, gate)):
            runner = __import__("threading").Thread(target=state._run_pattern_task, args=("JOB", model, task, plan, ranges))
            runner.start()
            self.assertTrue(gate["started"].wait(5))
            end = time.monotonic() + 5
            while state.task_jobs["JOB"]["completedUnits"] < 1:       # the first batch is recorded before we cancel
                self.assertLess(time.monotonic(), end)
                time.sleep(0.01)
            state.cancel_pattern_job("JOB", "snap")
            gate["release"].set()
            runner.join(5)
            job = state.task_jobs["JOB"]
            self.assertEqual(job["state"], "canceled")
            done = job["data"]["finishedAssignmentCount"]
            self.assertEqual(done, 3)                                           # in-flight batches finish, nothing new starts
            self.assertEqual(job["data"]["remainingAssignmentCount"], 4 - done)
            self.assertNotEqual(job["data"]["status"], "proposed")                  # a partial result is not a finished one
            kept = [c["id"] for c in job["data"]["proposals"]]
            before = list(calls)
            state.resume_pattern_job("JOB", "snap")
            self.wait(state, {"completed", "failed"})
        job = state.task_jobs["JOB"]
        self.assertEqual(job["state"], "completed")
        ids = [c["id"] for c in job["data"]["proposals"]]
        self.assertEqual(sorted(ids), [f"CAND-OB-{n:03}" for n in (0, 50, 100, 150)])
        self.assertEqual(len(ids), len(set(ids)))                                   # no duplicated candidate
        self.assertTrue(set(kept) <= set(ids))
        self.assertEqual(sorted(kept), ["CAND-OB-000", "CAND-OB-050", "CAND-OB-100"])
        for finished in ("OB-000", "OB-050", "OB-100"):
            self.assertEqual(calls.count(finished), 1, "a finished assignment must not be called again")
        self.assertEqual(sorted(set(calls) - set(before)), ["OB-150"])
        self.assertEqual(job["data"]["obligationCoverage"]["uncoveredObligationIds"], [])
        self.assertEqual(job["data"]["status"], "proposed")

    def test_resume_requires_a_canceled_job_and_the_current_snapshot(self):
        state, model, task, plan, ranges = make()
        calls = []
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider(calls)):
            state._run_pattern_task("JOB", model, task, plan, ranges)
            self.assertEqual(state.task_jobs["JOB"]["state"], "completed")
            with self.assertRaises(Changed):
                state.resume_pattern_job("JOB", "snap")                              # completed jobs are not resumed
            with self.assertRaises(Changed):
                state.resume_pattern_job("JOB", "other")                             # wrong snapshot
            with self.assertRaises(Changed):
                state.cancel_pattern_job("NOPE", "snap")
            state.task_jobs["JOB"].update(state="canceled", _pat={"plan": plan, "task": task})
            state.versions = (SimpleNamespace(snapshot_id="newer"),)
            with self.assertRaises(Changed):
                state.resume_pattern_job("JOB", "snap")                              # expired: snapshot changed
            self.assertEqual(state.task_jobs["JOB"]["state"], "stale")
        self.assertEqual(len(calls), 4)

    def test_completed_partial_job_retries_only_failed_assignments(self):
        state, model, task, plan, ranges = make()
        calls = []
        with patch.object(serve.task_router, "execute_pattern_assignment",
                          side_effect=self.provider(calls, fail={"OB-100"})):
            state._run_pattern_task("JOB", model, task, plan, ranges)
        job = state.task_jobs["JOB"]
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["data"]["status"], "incomplete_search")
        self.assertEqual(job["completedUnits"], len(plan.assignments) - 1)
        original = state.task_providers[0]
        for policy in (replace(original, enabled=False), replace(original, capabilities=frozenset()),
                       replace(original, allowed_sensitivity=frozenset()), replace(original, max_input_bytes=1),
                       replace(original, model_id="different")):
            state.task_providers = (policy,)
            with self.assertRaises(Changed):
                state.resume_pattern_job("JOB", "snap")
            self.assertEqual(job["state"], "completed")
        state.task_providers = (original,)
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider(calls)):
            state.resume_pattern_job("JOB", "snap")
            self.wait(state, {"completed", "failed"})
        self.assertEqual(job["data"]["status"], "proposed")
        self.assertEqual(calls.count("OB-100"), 2)
        self.assertEqual(calls.count("OB-000"), 1)
        self.assertEqual(job["completedUnits"], len(plan.assignments))

    def test_failed_assignment_is_retried_by_resume_not_counted_as_done(self):
        state, model, task, plan, ranges = make()
        calls = []
        first = self.provider(calls, fail={"OB-100"})
        def execute(*args, **kwargs):
            try:
                return first(*args, **kwargs)
            finally:
                assignment, read_range = args[3], args[4]
                context = json.loads(read_range(assignment.slices[0]))
                if context["requirements"][0]["obligations"][0]["obligationId"] == "OB-100":
                    state.cancel_pattern_job("JOB", "snap")                             # cancel while the failure is in flight
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=execute):
            state._run_pattern_task("JOB", model, task, plan, ranges)
        job = state.task_jobs["JOB"]
        self.assertEqual(job["state"], "canceled")
        self.assertNotIn("OB-100", " ".join(c["id"] for c in job["data"]["proposals"]))
        self.assertNotIn("provider down", json.dumps(job["data"]))
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider(calls)):
            state.resume_pattern_job("JOB", "snap")
            self.wait(state, {"completed", "failed"})
        job = state.task_jobs["JOB"]
        self.assertEqual(job["data"]["status"], "proposed")
        self.assertEqual(calls.count("OB-100"), 2)                                   # the failed one ran again
        self.assertEqual(calls.count("OB-000"), 1)                                   # finished ones did not

    def test_the_same_candidate_returned_by_two_assignments_is_kept_once(self):
        state, model, task, plan, ranges = make()
        def execute(_m, _t, _p, assignment, reader, _a, **_k):
            context = json.loads(reader(assignment.slices[0]))
            ids = [ob["obligationId"] for r in context["requirements"] for ob in r["obligations"]]
            return {"proposals": [{"id": "CAND-SAME", "expected": [{"obligationRefs": ids}]}],
                    "unresolved": [], "searchedArtifactIds": []}
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=execute):
            state._run_pattern_task("JOB", model, task, plan, ranges)
        self.assertEqual([c["id"] for c in state.task_jobs["JOB"]["data"]["proposals"]], ["CAND-SAME"])

    def test_dropped_duplicate_candidates_are_counted_for_the_user(self):
        state, model, task, plan, ranges = make()
        def execute(_m, _t, _p, assignment, reader, _a, **_k):
            context = json.loads(reader(assignment.slices[0]))
            ids = [ob["obligationId"] for r in context["requirements"] for ob in r["obligations"]]
            return {"proposals": [{"id": "CAND-SAME", "expected": [{"obligationRefs": ids}]}],
                    "unresolved": [], "searchedArtifactIds": []}
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=execute):
            state._run_pattern_task("JOB", model, task, plan, ranges)
        self.assertEqual(state.task_jobs["JOB"]["data"]["duplicateCandidateCount"], len(plan.assignments) - 1)

    def test_generated_ids_do_not_hide_duplicate_behavior_or_leak_to_another_job(self):
        def execute(_m, _t, _p, assignment, reader, _a, **_k):
            context = json.loads(reader(assignment.slices[0]))
            obligation = context["requirements"][0]["obligations"][0]["obligationId"]
            def candidate(suffix):
                return dict(id="AI-" + obligation + suffix, title="Proposal " + suffix,
                    requirements=["REQ-ONE"], viewpoints=["FUNCTIONAL"], method="simulation", preconditions=[],
                    stimulus=[dict(id="ST-" + suffix, event="posedge clk", action="read", repeat=1)],
                    expected=[dict(id="CP-" + suffix, stimulusRef="ST-" + suffix, timing="next edge",
                                   expected="response", observables=["data"], obligationRefs=[obligation])])
            return dict(proposals=[candidate("A"), candidate("B")], unresolved=[], searchedArtifactIds=[])

        for _ in range(2):
            state, model, task, plan, ranges = make()
            with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=execute):
                state._run_pattern_task("JOB", model, task, plan, ranges)
            data = state.task_jobs["JOB"]["data"]
            self.assertEqual(len(data["proposals"]), len(plan.assignments))
            self.assertEqual(data["duplicateCandidateCount"], len(plan.assignments))
            self.assertEqual(data["remainingAssignmentCount"], 0)

    def test_a_cancel_requested_while_queued_is_not_lost_when_the_worker_starts(self):
        state, model, task, plan, ranges = make()
        state.task_jobs["JOB"]["_pat"] = {"model": model, "task": task, "plan": plan, "context": ranges,
            "candidates": [], "unresolved": {}, "searched": set(), "finished": set(), "failed": set(), "truncated": False}
        state.cancel_pattern_job("JOB", "snap")                                       # job is still 'queued'
        calls = []
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider(calls)):
            state._run_pattern_task("JOB")
        self.assertEqual(state.task_jobs["JOB"]["state"], "canceled")
        self.assertEqual(calls, [])

    def test_terminal_jobs_release_their_context_and_canceled_ones_keep_it(self):
        state, model, task, plan, ranges = make()
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider([])):
            state._run_pattern_task("JOB", model, task, plan, ranges)
        self.assertNotIn("_pat", state.task_jobs["JOB"])
        state2, model, task, plan, ranges = make()
        gate = {"started": Event(), "release": Event(), "count": []}
        state2.task_jobs["JOB"]["_cancelRequested"] = True
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider([])):
            state2._run_pattern_task("JOB", model, task, plan, ranges)
        self.assertEqual(state2.task_jobs["JOB"]["state"], "canceled")
        self.assertIn("_pat", state2.task_jobs["JOB"])

    def test_an_rtl_job_cannot_be_resumed_as_a_pattern_job(self):
        state, *_ = make()
        state.task_jobs["JOB"].update(state="canceled", _task=object(), _plan=object())
        with self.assertRaises(Changed):
            state.resume_pattern_job("JOB", "snap")
        with self.assertRaises(Changed):
            state.cancel_pattern_job("JOB", "snap")

    def test_new_pattern_job_does_not_inherit_a_completed_rtl_job(self):
        state, model, task, plan, ranges = make()
        state.task_slots.release()
        state.task_jobs["JOB"].update(state="completed", data={"proposals": [{"id": "RTL-SUCCESS"}]})
        state.task_plans = {task.task_id: None}
        with patch.object(state, "_current_task_plan_locked", return_value=(model, task, plan, ranges)), \
                patch.object(serve.threading.Thread, "start"):
            accepted = state.execute_pattern_task(dict(taskId=task.task_id, snapshotId="snap"))
        self.addCleanup(state.task_slots.release)
        self.assertNotEqual(accepted["jobId"], "JOB")
        new_job = state.task_jobs[accepted["jobId"]]
        self.assertIsNone(new_job["data"])
        self.assertEqual(new_job["completedUnits"], 0)
        self.assertEqual(new_job["_pat"]["candidates"], [])
        self.assertEqual(len(new_job["_pat"]["finished"]), 0)

    def canceled_with_one_finished(self):
        state, model, task, plan, ranges = make()
        state.task_slots.release()
        pat = state._new_pattern_state(model, task, plan, dict(ranges))
        pat["finished"].add(0)
        state.task_jobs["JOB"].update(state="canceled", _pat=pat)
        return state, plan, pat

    def test_resume_revalidates_context_digest_and_marks_job_stale(self):
        for mode in ("tampered", "missing", "resized"):
            with self.subTest(mode=mode):
                state, plan, pat = self.canceled_with_one_finished()
                ref = plan.assignments[1].slices[0]
                payload = pat["context"][ref.range_id]
                if mode == "tampered":
                    pat["context"][ref.range_id] = bytes([payload[0] ^ 1]) + payload[1:]
                elif mode == "missing":
                    del pat["context"][ref.range_id]
                else:
                    pat["context"][ref.range_id] = payload + b" "
                with patch.object(serve.task_router, "execute_pattern_assignment") as provider, \
                        patch.object(serve.threading, "Thread") as thread:
                    with self.assertRaises(Changed):
                        state.resume_pattern_job("JOB", "snap")
                    provider.assert_not_called()
                    thread.assert_not_called()
                self.assertEqual(state.task_jobs["JOB"]["state"], "stale")
                self.assertTrue(state.task_slots.acquire(blocking=False))

    def test_rtl_job_success_is_not_carried_into_a_pattern_resume(self):
        state, model, task, plan, ranges = make()
        state.task_slots.release()
        state.task_jobs["RTL"] = {"jobId": "RTL", "taskId": "TASK-ONE", "snapshotId": "snap", "profileId": "default",
            "state": "completed", "completedUnits": 4, "totalUnits": 4, "message": "", "data": {"status": "proposed"},
            "diagnostics": [], "_task": object(), "_plan": plan, "_finishedAssignments": set(range(4))}
        state.task_jobs["JOB"].update(state="canceled", _pat=state._new_pattern_state(model, task, plan, ranges))
        self.assertEqual(len(state.task_jobs["JOB"]["_pat"]["finished"]), 0)
        with patch.object(serve.task_router, "execute_pattern_assignment") as provider:
            with self.assertRaises(Changed):
                state.resume_pattern_job("RTL", "snap")
            with self.assertRaises(Changed):
                state.cancel_pattern_job("RTL", "snap")
            provider.assert_not_called()
        self.assertEqual(state.task_jobs["RTL"]["state"], "completed")
        calls = []
        with patch.object(serve.task_router, "execute_pattern_assignment", side_effect=self.provider(calls)):
            state.resume_pattern_job("JOB", "snap")
            self.wait(state, {"completed", "failed"})
        self.assertEqual(sorted(calls), ["OB-000", "OB-050", "OB-100", "OB-150"])


if __name__ == "__main__":
    unittest.main()
