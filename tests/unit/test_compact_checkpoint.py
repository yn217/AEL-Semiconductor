import copy
from dataclasses import asdict, replace
import json
import sqlite3
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import serve
from task_router import PackedHeavyRanges
from task_router import ContextSlice, TaskRequest, TaskRouter, ProviderSpec
from task_router import _ConcatenatedSlices, prioritize_rtl_slices


class CompactCheckpointTest(unittest.TestCase):
    def test_checkpoint_reader_handles_split_utf8_and_tokens(self):
        from sael.server.checkpoint_stream import CheckpointReader
        data = '{"task":{"slices":[]},"plan":{"assignments":[],"unprocessedIndices":[12]},"note":"日本語"}'
        raw = data.encode()
        result = CheckpointReader((raw[i:i+1] for i in range(len(raw))), list).document()
        self.assertEqual(result["note"], "日本語")
        self.assertEqual(list(result["plan"]["unprocessedIndices"]), [12])
        with self.assertRaises(ValueError):
            CheckpointReader([b'{"note": 1X}'], list).document()

    def test_large_sequential_checkpoint_restores_compact_ranges_and_indices(self):
        refs = tuple(ContextSlice("ART", f"RTL-{i:08d}", i, i + 1, "a" * 64, 1, 1, 1)
                     for i in range(4100))
        task = replace(self.task, slices=refs)
        provider = ProviderSpec("ASTRA", "Astra", frozenset({task.kind}), 1000000,
                                frozenset({"internal"}), is_local=True)
        plan = TaskRouter(envelope_reserve=0).plan(task, [provider])
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE rtl_job_plan_chunks (job_id TEXT, ordinal INTEGER, payload BLOB, PRIMARY KEY(job_id,ordinal))")
            descriptor = json.loads(serve._store_chunked_plan(db, "JOB-LARGE", task, plan))
            restored, restored_plan = serve._deserialize_task_plan(serve._load_chunked_plan(db, "JOB-LARGE", descriptor))
        self.assertIsInstance(restored.slices, __import__("task_router")._PackedContextSlices)
        self.assertIsInstance(restored_plan.assignments[0].slices, __import__("task_router")._OrderedSliceView)
        self.assertEqual(restored.digest, task.digest)
        self.assertEqual(restored_plan, plan)

    def test_ordered_multi_file_view_roundtrips_checkpoint(self):
        parts = tuple(tuple(ContextSlice(artifact, f"RTL-{i:08d}", i * 10, (i + 1) * 10, "a" * 64)
                            for i in range(2500)) for artifact in ("ART-A", "ART-B"))
        source = _ConcatenatedSlices(parts)
        ordered = prioritize_rtl_slices(SimpleNamespace(), source, [],
                                        known_spans={"ART-B": [(24990, 25000)]})
        task = replace(self.task, slices=ordered)
        provider = ProviderSpec("ASTRA", "Astra", frozenset({task.kind}), 1000000,
                                frozenset({"internal"}), is_local=True)
        plan = TaskRouter(envelope_reserve=0).plan(task, [provider])
        self.assertEqual(plan.assignments[0].slices[0].artifact_id, "ART-B")
        self.assertEqual("".join(serve._iter_task_plan_json(task, plan)),
                         json.dumps(serve._serialize_task_plan(task, plan), ensure_ascii=False,
                                    separators=(",", ":")))
        restored, restored_plan = serve._deserialize_task_plan(serve._serialize_task_plan(task, plan))
        self.assertEqual(restored, task)
        self.assertEqual(restored.digest, task.digest)
        self.assertEqual(restored_plan, plan)

    def test_large_heavy_scope_restores_as_bitmap(self):
        refs = tuple(ContextSlice("ART-RTL", f"RTL-1-{i:08d}", i, i+1, "a"*64)
                     for i in range(4100))
        keys = ((ref.artifact_id, ref.range_id) for ref in refs)
        task = replace(self.task, slices=refs, heavy_ranges=PackedHeavyRanges(keys))
        plan = TaskRouter(envelope_reserve=0).plan(task, [
            ProviderSpec("ASTRA", "Astra", frozenset({task.kind}), 1000000,
                         frozenset({"internal"}), is_local=True)])
        restored, restored_plan = serve._deserialize_task_plan(serve._serialize_task_plan(task, plan))
        self.assertIsInstance(restored.heavy_ranges, PackedHeavyRanges)
        self.assertEqual(restored, task)
        self.assertEqual(restored_plan, plan)

    def test_heavy_ranges_restore_compact_and_legacy(self):
        for refs, packed in (
            (tuple(ContextSlice("ART-RTL", f"RTL-1-{i:08d}", i, i+1, "a"*64)
                   for i in range(8)), True),
            (self.refs, False),
        ):
            keys = frozenset((refs[i].artifact_id, refs[i].range_id) for i in (1, 3, 5))
            task = replace(self.task, slices=refs, heavy_ranges=PackedHeavyRanges(keys) if packed else keys)
            plan = TaskRouter(envelope_reserve=0).plan(task, [
                ProviderSpec("ASTRA", "Astra", frozenset({task.kind}), 1000,
                             frozenset({"internal"}), is_local=True)])
            wire = serve._serialize_task_plan(task, plan)
            restored, restored_plan = serve._deserialize_task_plan(wire)
            self.assertEqual(restored, task)
            self.assertEqual(restored_plan, plan)
            self.assertFalse(isinstance(restored.heavy_ranges, PackedHeavyRanges))
            wire["task"]["heavyIndices"].append(1)
            with self.assertRaises(ValueError):
                serve._deserialize_task_plan(wire)

    def test_large_checkpoint_reuses_range_index(self):
        class CountedTuple(tuple):
            scans = 0
            def __iter__(self):
                self.scans += 1
                return super().__iter__()
        for name in (lambda i: f"RTL-{i:08d}", lambda i: f"R-A{i:06d}"):
            refs = CountedTuple(ContextSlice("ART-RTL", name(i), i, i+1, "a"*64)
                                for i in range(5000))
            task = replace(self.task, slices=refs)
            self.assertEqual(task.range_positions((("ART-RTL", refs[-1].range_id),)), [4999])
            refs.scans = 0
            self.assertEqual(serve._checkpoint_ref_indices((refs[-1], refs[1], refs[-1]), task),
                             [4999, 1, 4999])
            wire = dict(artifactId="ART-RTL", rangeId=refs[-1].range_id, startByte=4999,
                        endByte=5000, digest="a"*64)
            self.assertEqual(serve._pack_checkpoint_data(dict(unprocessedRanges=[wire]), task), ({}, [4999]))
            with self.assertRaises(ValueError):
                serve._checkpoint_ref_indices((replace(refs[-1], digest="b"*64),), task)
            self.assertEqual(refs.scans, 0)

    def test_unprocessed_job_pages_only_expand_requested_ranges(self):
        job = dict(state='completed', _unprocessedRefs=self.refs)
        with patch.object(serve, '_range_wire', wraps=serve._range_wire) as wire:
            page = serve._rtl_job_range_page(job, 2, 3)
        self.assertEqual(page['total'], 8)
        self.assertEqual([r['rangeId'] for r in page['items']], ['RTL-2', 'RTL-3', 'RTL-4'])
        self.assertEqual(wire.call_count, 3)
        self.assertEqual(serve._rtl_job_range_page(job, 99, 3)['items'], [])
        with self.assertRaises(ValueError):
            serve._rtl_job_range_page(job, 0, 101)
        with self.assertRaises(serve.Changed):
            serve._rtl_job_range_page(dict(job, state='running'), 0, 3)
        legacy = dict(state='canceled', data={'unprocessedRanges': [{'rangeId': 'OLD'}]})
        self.assertEqual(serve._rtl_job_range_page(legacy, 0, 1)['items'], [{'rangeId': 'OLD'}])

    def test_internal_ranges_expand_only_for_full_response(self):
        refs = (self.refs[5], self.refs[1], self.refs[5])
        self.assertEqual(serve._checkpoint_ref_indices(refs, self.task), [5, 1, 5])
        job = dict.fromkeys(('jobId', 'taskId', 'snapshotId', 'profileId', 'state',
                             'completedUnits', 'totalUnits', 'message', 'diagnostics'))
        job.update(data={'status': 'canceled'}, _unprocessedRefs=refs)
        with patch.object(serve, '_range_wire', side_effect=AssertionError('unexpected expansion')):
            compact = serve.State._public_task_job(job, compact=True)
        self.assertEqual(compact['data']['unprocessedRangeCount'], 3)
        full = serve.State._public_task_job(job)
        self.assertEqual([r['rangeId'] for r in full['data']['unprocessedRanges']],
                         ['RTL-5', 'RTL-1', 'RTL-5'])
        with self.assertRaises(ValueError):
            serve._checkpoint_ref_indices((replace(self.refs[0], digest='b' * 64),), self.task)

    def test_checkpoint_packs_only_requested_ranges(self):
        def row(ref):
            return dict(artifactId=ref.artifact_id, rangeId=ref.range_id, startByte=ref.start_byte,
                        endByte=ref.end_byte, digest=ref.digest)
        data = dict(status="canceled", unprocessedRanges=[row(self.refs[5]), row(self.refs[1]), row(self.refs[5])])
        packed, indices = serve._pack_checkpoint_data(data, self.task)
        self.assertEqual(indices, [5, 1, 5])
        self.assertEqual(serve._unpack_checkpoint_data(packed, indices, self.task), data)
        class NoIteration:
            def __iter__(self):
                raise AssertionError("empty checkpoint should not scan slices")
        self.assertEqual(serve._pack_checkpoint_data(dict(unprocessedRanges=[]),
                         SimpleNamespace(slices=NoIteration())), ({}, []))
        with self.assertRaises(ValueError):
            serve._pack_checkpoint_data(dict(unprocessedRanges=[dict(row(self.refs[0]), digest="bad")]), self.task)

    def test_streamed_plan_matches_v3_across_batches(self):
        refs = tuple(ContextSlice("ART-RTL", f"RTL-{i}", i * 100, (i + 1) * 100, "a" * 64)
                     for i in range(600))
        task = replace(self.task, slices=refs, preamble="仕様".encode())
        plan = TaskRouter(envelope_reserve=0).plan(task, [
            ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}),
                         300, frozenset({"internal"}), is_local=True)])
        plan = replace(plan, diagnostics=("確認待ち",), unprocessed=refs[::2])
        self.assertEqual("".join(serve._iter_task_plan_json(task, plan)),
                         json.dumps(serve._serialize_task_plan(task, plan), ensure_ascii=False,
                                    separators=(",", ":")))

    def test_checkpoint_batch_thresholds(self):
        self.assertFalse(serve.rtl_checkpoint_due(7, 0.999))
        self.assertTrue(serve.rtl_checkpoint_due(8, 0.001))
        self.assertTrue(serve.rtl_checkpoint_due(1, 1.0))

    def setUp(self):
        self.refs = tuple(ContextSlice("ART-RTL", f"RTL-{i}", i * 100, (i + 1) * 100, "a" * 64)
                          for i in range(8))
        self.task = TaskRequest("TASK-ONE", "propose_rtl_links", "IP-ONE", "snapshot", "default", self.refs)
        provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}),
                                300, frozenset({"internal"}), is_local=True)
        self.plan = TaskRouter(envelope_reserve=0).plan(self.task, [provider])

    def test_roundtrip_shares_range_objects(self):
        encoded = serve._serialize_task_plan(self.task, self.plan)
        self.assertEqual("".join(serve._iter_task_plan_json(self.task, self.plan)),
                         json.dumps(encoded, ensure_ascii=False, separators=(",", ":")))
        self.assertEqual(encoded["formatVersion"], 3)
        self.assertNotIn("slices", encoded["plan"]["assignments"][0])
        task, plan = serve._deserialize_task_plan(json.loads(json.dumps(encoded)))
        self.assertEqual(task, self.task)
        self.assertEqual(plan, self.plan)
        self.assertIs(plan.assignments[0].slices[0], task.slices[0])
        self.assertTrue(all(ref.artifact_id is task.slices[0].artifact_id for ref in task.slices))

    def test_reject_invalid_indices(self):
        encoded = serve._serialize_task_plan(self.task, self.plan)
        for invalid in (-1, True, len(self.refs), "0"):
            value = copy.deepcopy(encoded)
            value["plan"]["assignments"][0]["sliceIndices"][0] = invalid
            with self.assertRaises(ValueError):
                serve._deserialize_task_plan(value)

    def test_legacy_format_still_loads(self):
        value = serve._serialize_task_plan(self.task, self.plan)
        value["task"]["slices"] = [asdict(ref) for ref in self.task.slices]
        value["formatVersion"] = 2
        task, plan = serve._deserialize_task_plan(value)
        self.assertEqual(task, self.task)
        self.assertEqual(plan, self.plan)
        value.pop("formatVersion")
        for assignment in value["plan"]["assignments"]:
            assignment["slices"] = [value["task"]["slices"][i] for i in assignment.pop("sliceIndices")]
        value["plan"]["unprocessed"] = [value["task"]["slices"][i]
                                         for i in value["plan"].pop("unprocessedIndices")]
        task, plan = serve._deserialize_task_plan(value)
        self.assertEqual(task, self.task)
        self.assertEqual(plan, self.plan)

    def test_compact_slice_shape_is_validated(self):
        encoded = serve._serialize_task_plan(self.task, self.plan)
        for invalid in ([], ["ART"], {}, encoded["task"]["slices"][0] + ["extra"]):
            value = copy.deepcopy(encoded)
            value["task"]["slices"][0] = invalid
            with self.assertRaises(ValueError):
                serve._deserialize_task_plan(value)

    def test_repeated_artifact_validation_preserves_rejection(self):
        value = serve._serialize_task_plan(self.task, self.plan)
        for artifact in ("invalid", "ART-RTL/../OTHER", "A" * 300 + "!"):
            broken = copy.deepcopy(value)
            broken["task"]["slices"][0][0] = artifact
            with self.assertRaises(ValueError):
                serve._deserialize_task_plan(broken)

    def test_plan_pages_are_bounded_and_ranges_are_addressable(self):
        page = serve._rtl_plan_page(self.plan, {"ASTRA": object()}, start=1, size=1)
        self.assertEqual(page["total"], len(self.plan.assignments))
        self.assertEqual(page["items"][0]["index"], 1)
        self.assertNotIn("ranges", page["items"][0])
        ranges = serve._rtl_plan_page(self.plan, {}, start=1, size=1, assignment=1)
        self.assertEqual(ranges["items"][0]["rangeId"], self.plan.assignments[1].slices[1].range_id)
        with self.assertRaises(ValueError):
            serve._rtl_plan_page(self.plan, {}, assignment=-1)
        with self.assertRaises(ValueError):
            serve._rtl_plan_page(self.plan, {}, size=101)
        unassigned = TaskRouter(envelope_reserve=0).plan(self.task, [])
        page = serve._rtl_plan_page(unassigned, {}, start=2, size=2, unprocessed=True)
        self.assertEqual(page["total"], len(self.refs))
        self.assertEqual(page["items"][0]["rangeId"], self.refs[2].range_id)
        with self.assertRaises(ValueError):
            serve._rtl_plan_page(unassigned, {}, assignment=0, unprocessed=True)

    def test_summary_plan_preserves_execution_policy(self):
        import model_loader
        root = Path(__file__).resolve().parents[2] / "examples/sync_fifo"
        with TemporaryDirectory() as tmp:
            provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}),
                                    2_000_000, frozenset({"internal"}), is_local=True)
            state = serve.State(SimpleNamespace(project=root, profile=None, task_cache=Path(tmp) / "jobs.db",
                task_providers=(provider,), task_adapters={"ASTRA": SimpleNamespace(
                    provider_id="ASTRA", model_id="Astra", is_local=True)}, external_send_enabled=False))
            model = model_loader.load(root)
            state.versions = (model,)
            body = {"snapshotId": model.snapshot_id, "artifactId": "ART-RTL",
                    "requirementIds": ["REQ-FIFO-003-A"], "summaryOnly": True}
            result = state.plan_rtl_task(body)
            self.assertTrue(result["canExecute"])
            budget = result["requestBudget"]
            self.assertIsNone(budget["remaining"])
            self.assertEqual(budget["reserved"], 0)
            self.assertEqual(budget["maximumReservations"], budget["plannedAssignments"])
            self.assertFalse(result["hasRemote"])
            self.assertGreater(result["assignmentCount"], 0)
            self.assertNotIn("ranges", result["assignments"][0])
            with self.assertRaises(ValueError):
                state.plan_rtl_task(dict(body, summaryOnly="true"))

    def test_pattern_plan_reports_retry_reservations(self):
        import model_loader
        root = Path(__file__).resolve().parents[2] / "examples/sync_fifo"
        with TemporaryDirectory() as tmp:
            provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_pattern"}),
                                    2_000_000, frozenset({"internal"}), is_local=True)
            state = serve.State(SimpleNamespace(project=root, profile=None, task_cache=Path(tmp) / "jobs.db",
                task_providers=(provider,), task_adapters={"ASTRA": SimpleNamespace(
                    provider_id="ASTRA", model_id="Astra", is_local=True, max_retries=2)},
                external_send_enabled=False))
            model = model_loader.load(root)
            state.versions = (model,)
            result = state.plan_pattern_task({"snapshotId": model.snapshot_id,
                "requirementIds": ["REQ-FIFO-003-A"]})
            budget = result["requestBudget"]
            self.assertGreater(budget["plannedAssignments"], 0)
            self.assertEqual(budget["maximumReservations"], 3 * budget["plannedAssignments"])

    def test_compact_progress_does_not_expand_remaining_ranges(self):
        job = dict(jobId="JOB", taskId="TASK", snapshotId="snapshot", profileId="default",
                   state="running", completedUnits=1, totalUnits=len(self.plan.assignments),
                   message="running", data={"status": "in_progress", "proposals": []}, diagnostics=[],
                   _plan=self.plan, _finishedAssignments={0})
        compact = serve.State._public_task_job(job, compact=True)["data"]
        self.assertNotIn("unprocessedRanges", compact)
        self.assertEqual(compact["remainingAssignmentCount"], len(self.plan.assignments) - 1)
        full = serve.State._public_task_job(job)["data"]
        self.assertEqual(len(full["unprocessedRanges"]),
                         sum(len(a.slices) for a in self.plan.assignments[1:]))
        self.assertNotIn("unprocessedRanges", job["data"])

    def test_checkpoint_plan_written_once_and_restored(self):
        root = Path(__file__).resolve().parents[2] / "examples/sync_fifo"
        with TemporaryDirectory() as tmp:
            server = SimpleNamespace(project=root, profile=None, task_cache=Path(tmp) / "jobs.db",
                                     task_providers=(), task_adapters={}, external_send_enabled=False)
            state = serve.State(server)
            job = dict(jobId="JOB-ONE", taskId=self.task.task_id, snapshotId=self.task.snapshot_id,
                profileId=self.task.profile_id, state="running", completedUnits=0,
                totalUnits=len(self.plan.assignments), message="running", data=None, diagnostics=[],
                _task=self.task, _plan=self.plan, _finishedAssignments=set())
            with patch.object(serve, "_iter_task_plan_json", wraps=serve._iter_task_plan_json) as serialize:
                state._persist_rtl_job_locked(job)
                job["completedUnits"] = 1
                job["data"] = {"status": "in_progress", "note": "x" * 100000}
                job["_finishedAssignments"].add(0)
                state._persist_rtl_job_locked(job)
                job["data"] = {"status": "canceled"}
                job["_unprocessedRefs"] = (self.refs[5], self.refs[1])
                state._persist_rtl_job_locked(job)
                self.assertEqual(serialize.call_count, 1)
            with (patch.object(serve, "_load_chunked_plan", wraps=serve._load_chunked_plan) as load,
                  patch.object(serve.json, "loads", wraps=json.loads) as parse):
                restarted = serve.State(server)
                load.assert_not_called()
                self.assertTrue(all(len(call.args[0]) < 4096 for call in parse.call_args_list))
                progress = restarted.rtl_job_progress("JOB-ONE", self.task.snapshot_id)
                self.assertEqual(progress["state"], "canceled")
                self.assertEqual(progress["completedUnits"], 1)
                self.assertEqual(progress, restarted.rtl_job_progress("JOB-ONE", self.task.snapshot_id))
                load.assert_not_called()
                with self.assertRaises(serve.Changed):
                    restarted.rtl_job_progress("JOB-ONE", "wrong-snapshot")
                load.assert_not_called()
                restored = restarted.task_jobs["JOB-ONE"]
                self.assertIs(restarted.task_jobs["JOB-ONE"], restored)
                load.assert_called_once()
            self.assertEqual(restored["_task"], self.task)
            self.assertEqual(restored["_plan"], self.plan)
            self.assertEqual(set(restored["_finishedAssignments"]), {0})
            self.assertEqual(restored["state"], "canceled")
            self.assertEqual(restored["_unprocessedRefs"], (self.refs[5], self.refs[1]))
            self.assertEqual(serve.State._public_task_job(restored, compact=True)["data"]["unprocessedRangeCount"], 2)

    def test_compact_poll_wire_reuses_only_unchanged_results(self):
        root = Path(__file__).resolve().parents[2] / "examples/sync_fifo"
        with TemporaryDirectory() as tmp:
            server = SimpleNamespace(project=root, profile=None, task_cache=Path(tmp) / "jobs.db",
                                     task_providers=(), task_adapters={}, external_send_enabled=False)
            state = serve.State(server)
            job = dict(jobId="JOB-ONE", taskId=self.task.task_id, snapshotId=self.task.snapshot_id,
                profileId=self.task.profile_id, state="running", completedUnits=0,
                totalUnits=len(self.plan.assignments), message="running", data={"status": "in_progress", "proposals": []},
                diagnostics=[], _task=self.task, _plan=self.plan, _finishedAssignments=set())
            state.task_jobs["JOB-ONE"] = job
            with patch.object(serve, "encode", wraps=serve.encode) as encode:
                progress = state.rtl_job_progress("JOB-ONE", self.task.snapshot_id)
                self.assertNotIn("data", progress)
                self.assertEqual(progress, state.rtl_job_progress("JOB-ONE", self.task.snapshot_id))
                encode.assert_not_called()
                first = state.compact_rtl_job_wire("JOB-ONE", self.task.snapshot_id)
                self.assertIs(first, state.compact_rtl_job_wire("JOB-ONE", self.task.snapshot_id))
                self.assertEqual(encode.call_count, 1)
                job.update(completedUnits=1, data={"status": "in_progress", "proposals": [{"id": "P"}]})
                job["_finishedAssignments"].add(0)
                self.assertGreater(state.rtl_job_progress("JOB-ONE", self.task.snapshot_id)["version"], progress["version"])
                updated = state.compact_rtl_job_wire("JOB-ONE", self.task.snapshot_id)
                self.assertEqual(encode.call_count, 2)
                self.assertEqual(json.loads(updated[0])["data"]["data"]["proposals"], [{"id": "P"}])
                with self.assertRaises(serve.Changed):
                    state.compact_rtl_job_wire("JOB-ONE", "wrong-snapshot")


if __name__ == "__main__":
    unittest.main()
