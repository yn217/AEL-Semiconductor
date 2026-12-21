"""Opt-in RTL plan/checkpoint benchmark. No browser or provider calls."""
import argparse
import json
import os
import platform
from pathlib import Path
import sys
import tracemalloc
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from task_router import _validate_slice_ids
from task_router import ContextSlice, TaskRequest, TaskRouter, ProviderSpec


def timed(fn):
    start = perf_counter()
    value = fn()
    return value, (perf_counter() - start) * 1000


def measured_allocation(fn):
    """Measure Python allocations for one response projection."""
    tracemalloc.start()
    try:
        value, elapsed = timed(fn)
        _, peak = tracemalloc.get_traced_memory()
        return value, round(elapsed, 2), peak
    finally:
        tracemalloc.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ranges", type=int, default=10000)
    parser.add_argument("--updates", type=int, default=10)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not 1 <= args.ranges <= 100000 or not 1 <= args.updates <= 1000:
        parser.error("ranges must be 1..100000 and updates 1..1000")
    refs = tuple(ContextSlice("ART-RTL", f"RTL-{i:08d}", i * 1024, (i + 1) * 1024, "a" * 64)
                 for i in range(args.ranges))
    _, validation_ms, validation_peak = measured_allocation(lambda: _validate_slice_ids(refs))
    _, legacy_validation_ms, legacy_validation_peak = measured_allocation(lambda: {r.range_id for r in refs})
    task = TaskRequest("TASK-BENCH", "propose_rtl_links", "IP-BENCH", "snapshot", "default", refs)
    _, dense_ms, dense_peak = measured_allocation(lambda: task.contains_slices((refs[-1],)))
    full_set_task = TaskRequest("TASK-SET", "propose_rtl_links", "IP-BENCH", "snapshot", "default", refs)
    _, set_ms, set_peak = measured_allocation(lambda: full_set_task.slice_set)
    del full_set_task
    lookup, lookup_ms, lookup_peak = measured_allocation(lambda: serve._task_slice_position_lookup(task))
    positions, positions_ms, positions_peak = measured_allocation(
        lambda: {ref: i for i, ref in enumerate(refs)})
    assert lookup(refs[-1]) == positions[refs[-1]]
    del positions
    def proposal():
        return [{"to": {"id": ref.artifact_id}, "extensions": {"rangeId": ref.range_id}}
                for ref in reversed(refs[-min(500, len(refs)):])]
    legacy, indexed = proposal(), proposal()
    _, scan_sort_ms = timed(lambda: serve.order_rtl_proposals(legacy, refs))
    _, indexed_sort_ms = timed(lambda: serve.order_rtl_proposals(indexed, refs, task=task))
    assert legacy == indexed
    provider = ProviderSpec("ASTRA", "Astra", frozenset({task.kind}), 16384,
                            frozenset({"internal"}), is_local=True)
    plan, plan_ms = timed(lambda: TaskRouter(envelope_reserve=0).plan(task, [provider]))
    page, page_ms = timed(lambda: serve._rtl_plan_page(plan, {"ASTRA": True}))
    encoded, encode_ms = timed(lambda: json.dumps(serve._serialize_task_plan(task, plan),
                                                   separators=(",", ":")))
    assert len(page["items"]) <= 50 and page["total"] == len(plan.assignments)
    with TemporaryDirectory() as tmp:
        server = SimpleNamespace(project=Path(tmp), profile=None, task_cache=Path(tmp) / "jobs.db",
                                 task_providers=(), task_adapters={}, external_send_enabled=False)
        state = serve.State(server)
        job = dict(jobId="JOB-BENCH", taskId=task.task_id, snapshotId=task.snapshot_id,
            profileId=task.profile_id, state="running", completedUnits=0, totalUnits=len(plan.assignments),
            message="benchmark", data=None, diagnostics=[], _task=task, _plan=plan, _finishedAssignments=set())
        projection = dict(job, state="completed", data={"status": "incomplete_search"}, _unprocessedRefs=refs)
        compact, compact_ms, compact_peak = measured_allocation(
            lambda: serve.State._public_task_job(projection, compact=True))
        full, full_ms, full_peak = measured_allocation(lambda: serve.State._public_task_job(projection))
        assert compact["data"]["unprocessedRangeCount"] == len(full["data"]["unprocessedRanges"]) == len(refs)
        del full
        _, initial_ms = timed(lambda: state._persist_rtl_job_locked(job))
        def update():
            for i in range(args.updates):
                if i < len(plan.assignments):
                    job["_finishedAssignments"].add(i)
                job["completedUnits"] = len(job["_finishedAssignments"])
                state._persist_rtl_job_locked(job)
        _, updates_ms = timed(update)
        restored_state, restore_ms = timed(lambda: serve.State(server))
        progress, progress_ms = timed(lambda: restored_state.rtl_job_progress("JOB-BENCH", task.snapshot_id))
        assert progress["completedUnits"] == job["completedUnits"]
        assert serve.OrderedDict.__getitem__(restored_state.task_jobs, "JOB-BENCH").get("_restorePending")
        restored, first_load_ms = timed(lambda: restored_state.task_jobs["JOB-BENCH"])
        assert restored["_task"].digest == task.digest
        assert restored["_finishedAssignments"] == job["_finishedAssignments"]
        db_bytes = server.task_cache.stat().st_size
    report = json.dumps(dict(environment={"python": platform.python_version(), "os": platform.platform(),
        "machine": platform.machine(), "logicalCpus": os.cpu_count()},
        scope="Synthetic plan, SQLite checkpoint and Python response projection; excludes browser and provider latency. Projection timing includes tracemalloc overhead; peaks exclude pre-existing inputs.",
        ranges=args.ranges, assignments=len(plan.assignments), plan_ms=round(plan_ms, 2),
        validation_ms=validation_ms, validation_peak_bytes=validation_peak,
        legacy_id_set_ms=legacy_validation_ms, legacy_id_set_peak_bytes=legacy_validation_peak,
        membership_index_mode="dense" if task._dense_slice_index is not None else "full_set",
        dense_membership_index_ms=dense_ms, dense_membership_index_peak_bytes=dense_peak,
        full_membership_set_ms=set_ms, full_membership_set_peak_bytes=set_peak,
        checkpoint_lookup_ms=lookup_ms, checkpoint_lookup_peak_bytes=lookup_peak,
        full_positions_ms=positions_ms, full_positions_peak_bytes=positions_peak,
        scan_sort_ms=round(scan_sort_ms, 2), indexed_sort_ms=round(indexed_sort_ms, 2),
        page_ms=round(page_ms, 2), plan_encode_ms=round(encode_ms, 2), plan_bytes=len(encoded.encode()),
        initial_checkpoint_ms=round(initial_ms, 2), updates=args.updates,
        startup_ms=round(restore_ms, 2), restored_progress_ms=round(progress_ms, 3), first_job_load_ms=round(first_load_ms, 2),
        compact_projection_ms=compact_ms, compact_projection_peak_bytes=compact_peak,
        full_projection_ms=full_ms, full_projection_peak_bytes=full_peak,
        update_mean_ms=round(updates_ms / args.updates, 2), sqlite_bytes=db_bytes), indent=2)
    if args.report:
        args.report.write_text(report + "\n", encoding="utf8")
    print(report)


if __name__ == "__main__":
    main()
