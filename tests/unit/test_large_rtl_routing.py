import sys
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Barrier, Event, Lock
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from source_index import Changed, open_source
import task_router
from task_router import prepare_rtl_task, TaskRouter, ProviderSpec
from task_router import ContextSlice, TaskRequest
from serve import State


class LargeRtlRoutingTest(unittest.TestCase):
    def test_large_partition_uses_compact_ranges_and_restores_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "large.sv"
            path.write_bytes(b"a" * 4100)
            source = open_source(path)
            result = task_router.source_context_slices(source=source, artifact_id="RTL",
                                                       max_slice_bytes=1)
            self.assertIsInstance(result.slices, task_router._PackedContextSlices)
            entries = ((r.start_byte, r.end_byte, r.start_line, r.end_line,
                        r.digest, r.json_text_bytes) for r in result.slices)
            restored = task_router._restore_partition(source, "RTL", "SRC", 1,
                                                       "fixed_byte_fallback", entries)
            self.assertEqual(restored.slices, result.slices)
            self.assertEqual(restored.slices[-1].range_id, "SRC-00004099")
            with self.assertRaises(IndexError):
                restored.slices[4100]
            packed_task = TaskRequest("TASK", "propose_rtl_links", "PROJECT", "SNAP", "profile",
                                      restored.slices)
            plain_task = TaskRequest("TASK", "propose_rtl_links", "PROJECT", "SNAP", "profile",
                                     tuple(restored.slices))
            self.assertEqual(packed_task.digest, plain_task.digest)
            self.assertTrue(packed_task.contains_slices([plain_task.slices[-1]]))
            provider = ProviderSpec("ASTRA", "Astra", frozenset({packed_task.kind}), 1000000,
                                    frozenset({"internal"}), is_local=True)
            router = TaskRouter(envelope_reserve=0)
            self.assertEqual(router.plan(packed_task, [provider]), router.plan(plain_task, [provider]))

    def test_oversized_manifest_is_rejected_before_rtl_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.sv'
            path.write_bytes(b'module top; endmodule\n')
            source = open_source(path)
            model = SimpleNamespace(records={
                'ART-RTL': dict(id='ART-RTL', kind='Artifact', artifactKind='rtl',
                                path='rtl/' + 'x' * (256 * 1024)),
                'REQ-ONE': dict(kind='Requirement', title='Check', statement='Behavior')},
                sources={'ART-RTL': source}, config={'projectId': 'IP-ONE'},
                snapshot_id='snap', profile='default')
            with self.assertRaisesRegex(ValueError, 'source manifest context exceeds'):
                prepare_rtl_task(model, 'ART-RTL', 'TASK-ONE', ['REQ-ONE'])

    def test_source_ordered_ranges_reuse_input_and_preserve_digest(self):
        refs = tuple(ContextSlice("ART-RTL", f"RTL-{i:08d}", i, i + 1, "a" * 64)
                     for i in range(5000))
        self.assertIs(task_router._source_ordered_slices(refs), refs)
        reversed_refs = tuple(reversed(refs))
        self.assertEqual(tuple(task_router._source_ordered_slices(reversed_refs)), refs)
        self.assertEqual(task_router._range_coordinate_digest(refs),
                         task_router._range_coordinate_digest(reversed_refs))

    def test_large_task_validation_can_be_cancelled(self):
        refs = tuple(ContextSlice('ART-RTL', f'RTL-{i:08d}', i, i + 1, 'a' * 64)
                     for i in range(4096))

        class CancelDuringValidation:
            checks = 0

            def is_set(self):
                self.checks += 1
                return self.checks >= 2

        with self.assertRaises(task_router.source_index.IndexCancelled):
            TaskRequest('TASK-ONE', 'propose_rtl_links', 'PROJECT-ONE', 'snapshot', 'default',
                        refs, cancel_event=CancelDuringValidation())
        with self.assertRaises(task_router.source_index.IndexCancelled):
            task_router._validate_slice_ids(tuple(reversed(refs)), CancelDuringValidation())

    def test_packed_scope_rejects_unknown_ids_in_dense_and_sparse_plans(self):
        refs = tuple(ContextSlice('ART-RTL', f'RTL-{i:08d}', i, i + 1, 'a' * 64)
                     for i in range(4096))
        for count in (2, 2048):
            with self.subTest(count=count):
                keys = [('ART-RTL', r.range_id) for r in refs[:count]]
                keys.append(('ART-OTHER', 'RTL-00000000'))
                with self.assertRaisesRegex(ValueError, 'unknown RTL routing range'):
                    TaskRequest('TASK-ONE', 'propose_rtl_links', 'PROJECT-ONE', 'snapshot', 'default',
                                refs, heavy_ranges=task_router.PackedHeavyRanges(keys))

    def test_routing_scope_representation_switches_at_bound(self):
        def keys(count):
            return (("ART-RTL", f"RTL-1-{i:08d}") for i in range(count))
        small = task_router.compact_heavy_ranges(keys(4096))
        large = task_router.compact_heavy_ranges(keys(4097))
        self.assertIsInstance(small, frozenset)
        self.assertIsInstance(large, task_router.PackedHeavyRanges)
        self.assertEqual(large, frozenset(keys(4097)))
        self.assertIn(("ART-RTL", "RTL-1-00004096"), large)
        self.assertNotIn(("ART-RTL", "RTL-1-00004097"), large)

    def test_packed_heavy_ranges_preserve_routing_and_digest(self):
        from dataclasses import replace
        refs = tuple(ContextSlice("ART-RTL", f"RTL-1-{i:08d}", i, i+1, "a"*64)
                     for i in range(10000))
        keys = frozenset((ref.artifact_id, ref.range_id) for i, ref in enumerate(refs) if i % 3 == 0)
        packed = task_router.PackedHeavyRanges(iter(keys))
        self.assertEqual(packed, keys)
        self.assertEqual(len(packed), len(keys))
        self.assertNotIn(("ART-RTL", "RTL-1-00000001"), packed)
        task = TaskRequest("TASK-ONE", "propose_rtl_links", "PROJECT-ONE", "snapshot", "default",
                           refs, heavy_ranges=keys)
        compact = replace(task, heavy_ranges=packed)
        self.assertEqual(compact.digest, task.digest)
        providers = [ProviderSpec(name, name, frozenset({task.kind}), 1000000,
                                  frozenset({"internal"}), is_local=True) for name in ("ASTRA", "OTHER")]
        router = TaskRouter(large_context_threshold=1)
        self.assertEqual(router.plan(compact, providers), router.plan(task, providers))
        with self.assertRaises(AttributeError):
            packed._count = 0

    def test_sparse_lexical_windows_match_identifier_oracle(self):
        import random
        import re
        rng = random.Random(42)
        identifier = re.compile(rb"(?<![A-Za-z0-9_$])ready(?![A-Za-z0-9_$])")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "random.sv"
            for _ in range(25):
                raw = b"".join(rng.choice((b" ready ", b" xready ", b" ready_extra ",
                                           b" x ", b"\n", b" " * 1000)) for _ in range(300))
                path.write_bytes(raw)
                source = open_source(path)
                refs, end = [], 0
                for start in sorted(rng.sample(range(len(raw) - 100), 20)):
                    if start < end:
                        continue
                    end = start + rng.randint(1, 100)
                    refs.append(ContextSlice("ART-RTL", f"R-{len(refs)}", start, end, "a" * 64))
                matches = list(identifier.finditer(raw))
                expected = []
                for ref in refs:
                    for match in matches:
                        if ref.start_byte <= match.start() < ref.end_byte:
                            expected.append(("ready", match.start(), match.end()))
                            break
                self.assertEqual(list(task_router.large_rtl_search_hints(None, source, refs, {"ready"})),
                                 expected)

    def test_sparse_lexical_windows_skip_unselected_bytes(self):
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sparse.sv"
            gap = 2 * 1024 * 1024
            raw = b" ready " + b" " * gap + b" xready ready " + b" " * gap + b" ready "
            path.write_bytes(raw)
            source = open_source(path)
            middle = raw.index(b" xready")
            last = raw.rindex(b" ready ")
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, 7, "a" * 64),
                    ContextSlice("ART-RTL", "R-TWO", middle + 2, middle + 14, "b" * 64),
                    ContextSlice("ART-RTL", "R-THREE", last, len(raw), "c" * 64))
            reads = []
            class CountedStream:
                def __init__(self, stream):
                    self.stream = stream
                def __getattr__(self, name):
                    return getattr(self.stream, name)
                def read(self, size=-1):
                    data = self.stream.read(size)
                    reads.append(len(data))
                    return data
            class CountedPath:
                def stat(self):
                    return path.stat()
                @contextmanager
                def open(self, mode):
                    with path.open(mode) as stream:
                        yield CountedStream(stream)
            source.path = CountedPath()
            hints = task_router.large_rtl_search_hints(None, source, refs, {"ready"})
            self.assertEqual([start for _, start, _ in hints], [1, middle + 8, last + 1])
            self.assertLess(sum(reads), 2048)

    def test_dense_range_validation_and_sparse_fallback(self):
        refs = tuple(ContextSlice("ART-RTL", f"RTL-{i:08d}", i, i + 1, "a" * 64) for i in range(4096))
        dense = task_router._validate_slice_ids(refs)["ART-RTL"]
        self.assertIsInstance(dense, task_router._SortedRangeIds)
        self.assertIn("RTL-00004095", dense)
        self.assertNotIn("RTL-00004096", dense)
        self.assertNotIn(1, dense)
        shuffled = task_router._validate_slice_ids(tuple(reversed(refs)))["ART-RTL"]
        self.assertIsInstance(shuffled, task_router._DenseRangeIds)
        self.assertIn("RTL-00004095", shuffled)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            task_router._validate_slice_ids((*refs[:-1], refs[0]))
        sparse = (*refs[:-1], ContextSlice("ART-RTL", "RTL-00009000", 9000, 9001, "a" * 64))
        self.assertIn("RTL-00009000", task_router._validate_slice_ids(sparse)["ART-RTL"])
        self.assertIsInstance(task_router._validate_slice_ids(tuple(reversed(sparse)))["ART-RTL"], set)

    def test_file_scan_lookahead_is_bounded_and_ordered(self):
        release, window_done, lock = Event(), Event(), Lock()
        started = []
        def scan(index):
            with lock:
                started.append(index)
                if len(started) == 8:
                    window_done.set()
            if index == 0 and not release.wait(5):
                raise TimeoutError("first scan was not released")
            return index
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(lambda: list(task_router._bounded_rtl_scans(list(range(100)), scan, Event())))
            try:
                self.assertTrue(window_done.wait(3))
                with lock:
                    self.assertEqual(sorted(started), list(range(8)))
            finally:
                release.set()
            self.assertEqual(result.result(timeout=5), list(range(100)))

    def test_file_scan_streams_before_later_files_finish(self):
        release, stop = Event(), Event()
        def scan(index):
            if index and not release.wait(5):
                raise TimeoutError('later scan was not released')
            return index
        scans = task_router._bounded_rtl_scans(list(range(20)), scan, stop)
        try:
            self.assertEqual(next(scans), 0)
        finally:
            release.set()
            scans.close()
        self.assertTrue(stop.is_set())

    def test_multi_file_planning_scans_independently_and_keeps_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources = {}
            for artifact in ("ART-A", "ART-B"):
                path = Path(tmp) / (artifact + ".sv")
                path.write_bytes(("module " + artifact.replace("-", "_") + "; endmodule\n").encode())
                sources[artifact] = open_source(path)
            model = SimpleNamespace(
                records={**{key: dict(id=key, kind="Artifact", artifactKind="rtl") for key in sources},
                         "REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                                         applicability=dict(profiles=["default"]))},
                sources=sources, sv_indexes={}, sv_unit_ranges={},
                config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default")
            barrier = Barrier(2)

            def scan(root, source, slices, words, cancel, **kwargs):
                barrier.wait(timeout=5)
                return []

            with (patch.object(task_router, "RTL_STREAM_PLAN_BYTES", 8),
                  patch.object(task_router, "_rtl_planning_units", return_value={}),
                  patch.object(task_router, "large_rtl_search_hints", side_effect=scan),
                  patch.object(task_router, "selected_module_dependency_hints", return_value=[])):
                task, context = prepare_rtl_task(model, ["ART-A", "ART-B"], "TASK-ONE",
                                                 ["REQ-ONE"], max_slice_bytes=64)
            self.assertTrue(context.complete)
            self.assertEqual([ref.artifact_id for ref in task.slices], ["ART-A", "ART-B"])

    def test_multi_file_planning_cancels_other_scans_on_failure(self):
        import time
        with tempfile.TemporaryDirectory() as tmp:
            sources = {}
            for artifact in ("ART-A", "ART-B"):
                path = Path(tmp) / (artifact + ".sv")
                path.write_bytes(("module " + artifact.replace("-", "_") + "; endmodule\n").encode())
                sources[artifact] = open_source(path)
            model = SimpleNamespace(
                records={**{key: dict(id=key, kind="Artifact", artifactKind="rtl") for key in sources},
                         "REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                                         applicability=dict(profiles=["default"]))},
                sources=sources, sv_indexes={}, sv_unit_ranges={},
                config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default")
            barrier, stopped = Barrier(2), Event()

            def scan(root, source, slices, words, cancel, **kwargs):
                barrier.wait(timeout=5)
                if source.path.name == "ART-A.sv":
                    raise ValueError("scan failed")
                deadline = time.monotonic() + 5
                while not cancel.is_set() and time.monotonic() < deadline:
                    time.sleep(0.01)
                if cancel.is_set():
                    stopped.set()
                raise task_router.source_index.IndexCancelled("scan canceled")

            with (patch.object(task_router, "RTL_STREAM_PLAN_BYTES", 8),
                  patch.object(task_router, "_rtl_planning_units", return_value={}),
                  patch.object(task_router, "large_rtl_search_hints", side_effect=scan)):
                with self.assertRaisesRegex(ValueError, "scan failed"):
                    prepare_rtl_task(model, ["ART-A", "ART-B"], "TASK-ONE", ["REQ-ONE"], max_slice_bytes=64)
            self.assertTrue(stopped.is_set())

    def test_concurrent_lexical_search_retries_after_owner_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(b"assign ready = 1;\n")
            source = open_source(path)
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, source.stamp[2], "a"*64),)
            entered, waiting, release, canceled = Event(), Event(), Event(), Event()
            calls = []

            class ObservedFuture(Future):
                def result(self, timeout=None):
                    waiting.set()
                    return super().result(timeout)

            def scan(root, source, slices, words, cancel_event, **kwargs):
                calls.append(1)
                if len(calls) == 1:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError()
                    if cancel_event.is_set():
                        raise task_router.source_index.IndexCancelled("canceled")
                return [("ready", 7, 12)]

            with (patch.object(task_router, "Future", ObservedFuture),
                  patch.object(task_router, "_large_rtl_search_hints", side_effect=scan)):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(task_router.large_rtl_search_hints, None, source, refs, {"ready"}, canceled)
                    self.assertTrue(entered.wait(3))
                    second = pool.submit(task_router.large_rtl_search_hints, None, source, refs, {"ready"})
                    try:
                        self.assertTrue(waiting.wait(3))
                        canceled.set()
                    finally:
                        release.set()
                    with self.assertRaises(task_router.source_index.IndexCancelled):
                        first.result(timeout=3)
                    self.assertEqual(second.result(timeout=3), [("ready", 7, 12)])
            self.assertEqual(len(calls), 2)

    def test_concurrent_lexical_search_shares_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(b"assign ready = 1;\n")
            source = open_source(path)
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, source.stamp[2], "a"*64),)
            entered, waiting, release = Event(), Event(), Event()

            class ObservedFuture(Future):
                def result(self, timeout=None):
                    waiting.set()
                    return super().result(timeout)

            def scan(*args, **kwargs):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
                return [("ready", 7, 12)]

            with (patch.object(task_router, "Future", ObservedFuture),
                  patch.object(task_router, "_large_rtl_search_hints", side_effect=scan) as search):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(task_router.large_rtl_search_hints, None, source, refs, {"ready"})
                    self.assertTrue(entered.wait(3))
                    second = pool.submit(task_router.large_rtl_search_hints, None, source, refs, {"ready"})
                    try:
                        self.assertTrue(waiting.wait(3))
                    finally:
                        release.set()
                    self.assertEqual(first.result(timeout=3), second.result(timeout=3))
                self.assertEqual(search.call_count, 1)

    def test_rtl_windows_prefer_complete_lines_and_preserve_long_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.sv'
            raw = ('assign abc = xyz;\r\n' * 8 + '信号' * 30 + '\r\n').encode()
            path.write_bytes(raw)
            source = open_source(path)
            context = task_router.rtl_unit_context_slices('ART-RTL', source, {}, max_slice_bytes=48)
            pieces = [raw[r.start_byte:r.end_byte] for r in context.slices]
            self.assertEqual(b''.join(pieces), raw)
            self.assertTrue(context.complete)
            self.assertTrue(all(len(piece) <= 48 for piece in pieces))
            self.assertTrue(pieces[0].endswith(b'\r\n'))
            for piece in pieces:
                piece.decode('utf8', errors='strict')
            self.assertFalse(any(a.endswith(b'\r') and b.startswith(b'\n')
                                 for a, b in zip(pieces, pieces[1:])))

    def test_planning_reuses_core_units_and_does_not_cache_failed_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.sv'
            path.write_bytes(b'module top;\n' + b'assign a = b;\n' * 30 + b'endmodule\n')
            source = open_source(path)
            cancel = Event()
            model = SimpleNamespace(records={
                'ART-RTL': dict(id='ART-RTL', kind='Artifact', artifactKind='rtl'),
                'REQ-ONE': dict(kind='Requirement', title='Check', statement='Behavior',
                                applicability=dict(profiles=['default']))},
                sources={'ART-RTL': source}, sv_indexes={}, sv_unit_ranges={},
                config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default')
            from sv_adapter import module_units
            with patch.object(task_router, 'RTL_STREAM_PLAN_BYTES', 128), \
                 patch.object(model, 'sv_units', create=True,
                              side_effect=[ValueError('unsupported'), module_units(source)]) as scan:
                task, context = prepare_rtl_task(model, 'ART-RTL', 'TASK-ONE', ['REQ-ONE'],
                                                max_slice_bytes=64, cancel_event=cancel)
                self.assertTrue(context.complete)
                self.assertEqual(task.slices[-1].end_byte, source.stamp[2])
                self.assertFalse(model.sv_unit_ranges)
                units = task_router._rtl_planning_units(model, 'ART-RTL', cancel)
                self.assertIn('top', units)
                self.assertEqual(scan.call_args.args, ('ART-RTL', cancel))

    def test_medium_source_uses_streamed_planning_without_full_ast(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'medium.sv'
            path.write_bytes(b'module first;\n' + b'assign a = b;\n' * 30 +
                             b'endmodule\nmodule second; endmodule\n')
            source = open_source(path)
            model = SimpleNamespace(records={
                'ART-RTL': dict(id='ART-RTL', kind='Artifact', artifactKind='rtl'),
                'REQ-ONE': dict(kind='Requirement', title='Check', statement='Behavior',
                                applicability=dict(profiles=['default']))},
                sources={'ART-RTL': source}, sv_indexes={}, sv_unit_ranges={},
                config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default')
            with patch.object(task_router, 'RTL_STREAM_PLAN_BYTES', 128), \
                 patch('sv_adapter.parse', side_effect=AssertionError('full AST must not run')):
                task, context = prepare_rtl_task(model, 'ART-RTL', 'TASK-ONE', ['REQ-ONE'], max_slice_bytes=64)
            self.assertTrue(context.complete)
            self.assertEqual(context.strategy, 'lexical_module_packed')
            self.assertEqual(task.slices[0].start_byte, 0)
            self.assertEqual(task.slices[-1].end_byte, source.stamp[2])

    def test_default_threshold_streams_sub_mebibyte_rtl(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'medium.sv'
            path.write_bytes(b'module first;\n' + b'assign a = b;\n' * 45000 + b'endmodule\n')
            source = open_source(path)
            self.assertLess(source.stamp[2], 1024 * 1024)
            self.assertGreater(source.stamp[2], task_router.RTL_STREAM_PLAN_BYTES)
            model = SimpleNamespace(records={
                'ART-RTL': dict(id='ART-RTL', kind='Artifact', artifactKind='rtl'),
                'REQ-ONE': dict(kind='Requirement', title='Check', statement='Behavior')},
                sources={'ART-RTL': source}, sv_indexes={}, sv_unit_ranges={},
                config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default')
            with patch('sv_adapter.parse', side_effect=AssertionError('full AST must not run')):
                task, context = prepare_rtl_task(model, 'ART-RTL', 'TASK-ONE', ['REQ-ONE'])
            self.assertTrue(context.complete)
            self.assertEqual(context.strategy, 'lexical_module_packed')
            self.assertEqual(sum(ref.size_bytes for ref in task.slices), source.stamp[2])

    def test_unterminated_unit_keeps_source_as_byte_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'unfinished.sv'
            path.write_bytes(b'module complete; endmodule\nmodule unfinished;\nassign x = y;\n')
            source = open_source(path)
            model = SimpleNamespace(records={
                'ART-RTL': dict(id='ART-RTL', kind='Artifact', artifactKind='rtl'),
                'REQ-ONE': dict(kind='Requirement', title='Check', statement='Behavior')},
                sources={'ART-RTL': source}, sv_indexes={}, sv_unit_ranges={},
                config={'projectId': 'IP-ONE'}, snapshot_id='snap', profile='default')
            with patch.object(task_router, 'RTL_STREAM_PLAN_BYTES', 32):
                task, context = prepare_rtl_task(model, 'ART-RTL', 'TASK-ONE', ['REQ-ONE'])
            self.assertTrue(context.complete)
            self.assertEqual(context.strategy, 'fixed_byte_fallback')
            self.assertEqual(sum(ref.size_bytes for ref in task.slices), source.stamp[2])

    def test_approved_links_prioritize_without_excluding_unlinked_ranges(self):
        span = dict(startLine=1, startColumn=21, endLine=1, endColumn=25)
        traces = [dict(id=t, relation="implemented_by", **{"from": {"id": "REQ"},
                  "to": {"id": "RTL"}}, anchors=[{"anchorId": "A"}]) for t in ("OK", "DRAFT", "STALE")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(b"x" * 40)
            model = SimpleNamespace(by_kind={"Trace": traces}, valid_traces={"OK", "DRAFT"},
                reviews={"OK": {"decision": "approved"}, "STALE": {"decision": "approved"}},
                records={"A": {"artifact": "RTL"}}, resolved={"A"}, anchor_spans={"A": span},
                sources={"RTL": open_source(path)})
            known = task_router.approved_rtl_spans(model, ["REQ"], ["RTL"])
        self.assertEqual(known, {"RTL": [(20, 24)]})
        refs = tuple(ContextSlice("RTL", f"R-{i}", i * 10, (i + 1) * 10, "a" * 64) for i in range(4))
        ordered = task_router.prioritize_rtl_slices(model, refs, [], known_spans=known)
        self.assertEqual(ordered, (refs[2], refs[0], refs[1], refs[3]))

    def test_unused_declarations_skip_only_proven_unreferenced_seeds(self):
        check = task_router._unused_rtl_declarations
        raw = b"module m;\n  wire ready;\n  logic valid;\n  assign x = y;\nendmodule\n"
        self.assertTrue(check(raw, {"ready", "valid"}))
        self.assertFalse(check(raw, {"missing"}))
        self.assertFalse(check(raw + b"assign x = ready;\n", {"ready"}))
        self.assertTrue(check(raw + b"// ready \"quoted\" \\ path\n", {"ready"}))
        self.assertFalse(check(raw + b'initial $display("// ready");\n', {"ready"}))
        self.assertFalse(check(raw + b"`include \"other.svh\"\n", {"ready"}))
        self.assertFalse(check(b"wire ready = x;\n", {"ready"}))
        self.assertFalse(check(raw + b"\\escaped ", {"ready"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(raw)
            source = open_source(path)
            pos = raw.index(b"ready")
            with patch("sv_adapter.parse_module", side_effect=AssertionError("unnecessary AST")):
                hints = task_router.selected_module_dependency_hints(
                    None, source, [("m", 0, len(raw))], [("ready", pos, pos + 5)], {"ready"})
            self.assertEqual(hints, [])
            # A cached-project path must also avoid importing the native parser
            # when all selected seeds are unused declarations.
            with patch.dict(sys.modules, {"pyslang": None}), \
                 patch("importlib.metadata.version", return_value="11.0.0"), \
                 patch("sv_adapter.parse_module", side_effect=AssertionError("unnecessary AST")):
                hints = task_router.selected_module_dependency_hints(
                    Path(tmp), source, [("m", 0, len(raw))], [("ready", pos, pos + 5)], {"ready"})
            self.assertEqual(hints, [])

    def test_dependency_budget_prefers_distinct_requirement_terms(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            raw = b""
            modules, lexical = [], []
            for i in range(6):
                start = len(raw)
                raw += f"module m{i}; // signal_a signal_b\nendmodule\n".encode()
                modules.append((f"m{i}", start, len(raw)))
                a = raw.index(b"signal_a", start)
                lexical.append(("signal_a", a, a + 8))
                if i == 5:
                    b = raw.index(b"signal_b", start)
                    lexical.append(("signal_b", b, b + 8))
            path.write_bytes(raw)
            source = open_source(path)
            with patch("sv_adapter.parse_module", return_value=SimpleNamespace(parseLevel="L1-partial")) as parse:
                task_router.selected_module_dependency_hints(None, source, modules, lexical,
                                                             {"signal_a", "signal_b"})
            self.assertEqual(parse.call_count, 4)
            self.assertEqual(parse.call_args_list[0].args[1], "m5")

    def test_selected_module_dependency_hints_are_scoped_and_cached(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "rtl.sv"
            raw = (b"module fifo; assign wr_accept = valid & ready; "
                   b"assign count_next = wr_accept ? count + 1 : count; "
                   b"always_ff @(posedge clk) count_reg <= count_next; "
                   b"always_ff @(posedge clk) if (full) guarded <= data; endmodule\n"
                   b"module other; assign unrelated = wr_accept; endmodule\n")
            path.write_bytes(raw)
            source = open_source(path)
            end = raw.index(b"\n")
            pos = raw.index(b"wr_accept")
            modules = [("fifo", 0, end), ("other", end + 1, len(raw))]
            lexical = [("wr_accept", pos, pos + len(b"wr_accept"))]
            with patch.object(task_router.source_index, "cache_dir", return_value=root):
                hints = task_router.selected_module_dependency_hints(
                    root, source, modules, lexical, {"wr_accept"})
                self.assertTrue(any(b"count_reg" in raw[a:b] for _, a, b in hints), hints)
                self.assertTrue(all(b <= end for _, _, b in hints))
                with patch("sv_adapter.parse_module", side_effect=AssertionError("cache missed")):
                    cached = task_router.selected_module_dependency_hints(
                        root, source, modules, lexical, {"wr_accept"})
                self.assertEqual(cached, [list(x) for x in hints])
                with closing(sqlite3.connect(root / "rtl-partitions-v1.sqlite")) as db, db:
                    db.execute("UPDATE dependency_hints_v1 SET data=?", (b"broken",))
                self.assertEqual(task_router.selected_module_dependency_hints(
                    root, source, modules, lexical, {"wr_accept"}), hints)
                full = raw.index(b"full")
                control = task_router.selected_module_dependency_hints(
                    root, source, modules, [("full", full, full + 4)], {"full"})
                self.assertTrue(any(raw[a:b] == b"guarded <= data" for _, a, b in control))

    def test_saturated_windows_skip_unneeded_bytes_and_keep_boundaries(self):
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "skip.sv"
            boundary = 2 * 1024 * 1024
            raw = b"ready " + b" " * (boundary - 7) + b"xready ready " + b" " * 1024
            path.write_bytes(raw)
            source = open_source(path)
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, boundary, "a" * 64),
                    ContextSlice("ART-RTL", "R-TWO", boundary, len(raw), "b" * 64))
            reads = []
            class CountedStream:
                def __init__(self, stream):
                    self.stream = stream
                def __getattr__(self, name):
                    return getattr(self.stream, name)
                def read(self, size=-1):
                    data = self.stream.read(size)
                    reads.append(len(data))
                    return data
            class CountedPath:
                def stat(self):
                    return path.stat()
                @contextmanager
                def open(self, mode):
                    with path.open(mode) as stream:
                        yield CountedStream(stream)
            source.path = CountedPath()
            hints = task_router.large_rtl_search_hints(None, source, refs, {"ready"})
            self.assertEqual([start for _, start, _ in hints], [0, boundary + 6])
            self.assertLess(sum(reads), boundary // 2)

    def test_large_lexical_hints_cross_blocks_and_recover_cache(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "large.sv"
            raw = b" " * (256 * 1024 - 4) + b"wr_accept wr_accept_extra " + b" " * 100 + b"ready"
            path.write_bytes(raw)
            source = open_source(path)
            split = 256 * 1024 - 20
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, split, "a" * 64),
                    ContextSlice("ART-RTL", "R-TWO", split, len(raw), "b" * 64))
            with patch.object(task_router.source_index, "cache_dir", return_value=root):
                hints = task_router.large_rtl_search_hints(root, source, refs, {"wr_accept", "ready"})
                self.assertEqual([n for n, _, _ in hints], ["wr_accept", "ready"])
                self.assertEqual(raw[hints[0][1]:hints[0][2]], b"wr_accept")
                self.assertEqual(task_router.large_rtl_search_hints(root, source, refs, {"wr_accept", "ready"}),
                                 [list(x) for x in hints])
                with closing(sqlite3.connect(root / "rtl-partitions-v1.sqlite")) as db, db:
                    db.execute("UPDATE lexical_hints_v1 SET data=?", (b"broken",))
                self.assertEqual(task_router.large_rtl_search_hints(root, source, refs, {"wr_accept", "ready"}), hints)
                canceled = Event()
                canceled.set()
                with self.assertRaises(task_router.source_index.IndexCancelled):
                    task_router.large_rtl_search_hints(root, source, refs, {"ready"}, canceled)

    def test_many_common_prefix_words_match_whole_identifiers_across_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prefix.sv"
            words = {f"common_signal_{i:04}" for i in range(256)}
            raw = (b" " * (256 * 1024 - 5) + b"common_signal_0001 "
                   b"common_signal_0002_extra common_signal_0255\n")
            path.write_bytes(raw)
            source = open_source(path)
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, len(raw), "a" * 64),)
            hints = task_router.large_rtl_search_hints(None, source, refs, words)
            self.assertEqual([name for name, _, _ in hints], ["common_signal_0001", "common_signal_0255"])
            for name, start, end in hints:
                self.assertEqual(raw[start:end].decode(), name)

    def test_partition_coordinate_digest_reused_for_warm_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "sample.sv"
            path.write_bytes(b"assign ready = 1;\n")
            source = open_source(path)
            refs = (ContextSlice("ART-RTL", "R-ONE", 0, source.stamp[2], "a" * 64),)
            context = task_router.ContextSliceSet(refs, source.stamp[2], source.stamp[2], True)
            with patch.object(task_router.source_index, "cache_dir", return_value=root):
                digest = context.coordinate_digest
                expected = task_router.large_rtl_search_hints(root, source, refs, {"ready"})
                with patch.object(task_router, "_range_coordinate_digest", side_effect=AssertionError):
                    self.assertEqual(context.coordinate_digest, digest)
                    actual = task_router.large_rtl_search_hints(
                        root, source, refs, {"ready"}, coordinate_digest=context.coordinate_digest)
                self.assertEqual([list(item) for item in expected], actual)
                changed = task_router.ContextSliceSet(
                    (ContextSlice("ART-RTL", "R-ONE", 0, 5, "a" * 64),), 5, 5, True)
                self.assertNotEqual(digest, changed.coordinate_digest)

    def test_cached_and_fresh_plan_have_same_priority(self):
        import model_loader
        with tempfile.TemporaryDirectory() as tmp:
            import shutil
            project = shutil.copytree(ROOT / "examples/sync_fifo", Path(tmp) / "project",
                                      ignore=shutil.ignore_patterns(".sael-cache"))
            first_model = model_loader.load(project)
            first, _ = prepare_rtl_task(first_model, "ART-RTL", "TASK-ONE", ["REQ-FIFO-003-A"], max_slice_bytes=128)
            self.assertTrue(task_router.rtl_symbol_hints(project, first_model.sources["ART-RTL"]))
            hints = task_router.rtl_symbol_hints(project, first_model.sources["ART-RTL"])
            context = __import__("json").loads(first.preamble)["requirements"]
            self.assertEqual(first.slices, task_router.prioritize_rtl_slices(SimpleNamespace(),
                tuple(sorted(first.slices, key=lambda r: r.start_byte)), context, hints={"ART-RTL": hints}))
            second_model = model_loader.load(project)
            second, _ = prepare_rtl_task(second_model, "ART-RTL", "TASK-ONE", ["REQ-FIFO-003-A"], max_slice_bytes=128)
            self.assertEqual(first.slices, second.slices)
            self.assertEqual(first.digest, second.digest)
            # Partition and hint caches can be evicted independently.
            import sqlite3
            from contextlib import closing
            database = task_router.source_index.cache_dir(project) / "rtl-partitions-v1.sqlite"
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("DELETE FROM symbol_hints_v3")
            third, _ = prepare_rtl_task(model_loader.load(project), "ART-RTL", "TASK-ONE",
                                        ["REQ-FIFO-003-A"], max_slice_bytes=128)
            self.assertEqual(first.slices, third.slices)

    def test_symbol_hints_survive_restart_and_reject_corruption(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "rtl.sv"
            path.write_bytes(b"module top; endmodule\n")
            source = open_source(path)
            units = {"top": [(0, 21, 1, 1)]}
            with patch.object(task_router.source_index, "cache_dir", return_value=root):
                saved = task_router.rtl_symbol_hints(root, source, units)
                self.assertEqual(task_router.rtl_symbol_hints(root, source), [list(x) for x in saved])
                with closing(sqlite3.connect(root / "rtl-partitions-v1.sqlite")) as db, db:
                    db.execute("UPDATE symbol_hints_v3 SET data=?", (b"broken",))
                self.assertFalse(task_router.rtl_symbol_hints(root, source))

    def test_symbol_hint_budget_preserves_cached_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "rtl.sv"
            path.write_bytes(b"module top; endmodule\n")
            source = open_source(path)
            units = {"first": [(0, 2, 0, 0), (2, 4, 0, 0)], "later": [(4, 6, 0, 0)]}
            with patch.object(task_router.source_index, "cache_dir", return_value=root), \
                 patch.object(task_router, "_RTL_HINT_COUNT", 2):
                saved = task_router.rtl_symbol_hints(root, source, units)
                self.assertEqual(len(saved), 2)
                self.assertEqual(task_router.rtl_symbol_hints(root, source), [list(x) for x in saved])

    def test_symbol_priority_preserves_every_range_and_stable_order(self):
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i * 10, (i + 1) * 10, "a" * 64)
                     for i in range(4))
        model = SimpleNamespace(sv_indexes={"ART-RTL": SimpleNamespace(nodes=[
            {"locator": {"symbol": "fifo.wr_accept"}, "startByte": 21, "endByte": 25}])},
            sv_unit_ranges={"ART-RTL": {"special_unit": [(31, 38, 1, 1)]}})
        ordered = task_router.prioritize_rtl_slices(model, refs,
            [{"title": "wr_accept", "statement": "special_unit handles writes"}])
        self.assertEqual(ordered, (refs[2], refs[3], refs[0], refs[1]))
        self.assertEqual(set(ordered), set(refs))
        restored_order = task_router.prioritize_rtl_slices(SimpleNamespace(), refs,
            [{"title": "special_unit"}], hints={"ART-RTL": [("special_unit", 31, 38)]})
        self.assertEqual(restored_order, (refs[3], refs[0], refs[1], refs[2]))
        self.assertEqual(set(restored_order), set(refs))
        prose_order = task_router.prioritize_rtl_slices(SimpleNamespace(), refs,
            [{"statement": "the signal must be stable"}], hints={"ART-RTL": [("the", 31, 38)]})
        self.assertEqual(prose_order, refs)
        canceled = Event(); canceled.set()
        with self.assertRaises(task_router.source_index.IndexCancelled):
            task_router.prioritize_rtl_slices(model, refs, [], canceled)

    def test_large_priority_view_does_not_retain_generated_slices(self):
        from collections.abc import Sequence
        from weakref import WeakSet

        class TrackedSlice(ContextSlice):
            pass

        class GeneratedSlices(Sequence):
            def __init__(self):
                self.live = WeakSet()

            def __len__(self):
                return 5000

            def __getitem__(self, index):
                if not 0 <= index < len(self):
                    raise IndexError(index)
                item = TrackedSlice("ART-RTL", f"RANGE-{index:08d}", index * 10,
                                    (index + 1) * 10, "a" * 64)
                self.live.add(item)
                return item

        refs = GeneratedSlices()
        self.assertIs(task_router.prioritize_rtl_slices(SimpleNamespace(), refs, []), refs)
        ordered = task_router.prioritize_rtl_slices(SimpleNamespace(), refs, [],
                                                   known_spans={"ART-RTL": [(49990, 50000)]})
        self.assertEqual(len(refs.live), 0)
        self.assertEqual(len(ordered), 5000)
        self.assertEqual(ordered[0].range_id, "RANGE-00004999")
        self.assertEqual(ordered[-1].range_id, "RANGE-00004998")
        self.assertEqual([r.range_id for r in ordered[:3]],
                         ["RANGE-00004999", "RANGE-00000000", "RANGE-00000001"])

    def test_concatenated_slice_views_preserve_boundaries(self):
        view = task_router._ConcatenatedSlices([(), (1, 2), (), (3,), ()])
        self.assertEqual(tuple(view), (1, 2, 3))
        self.assertEqual(view[-1], 3)
        self.assertEqual(view[1:], (2, 3))
        self.assertEqual(view[::-1], (3, 2, 1))
        with self.assertRaises(IndexError):
            _ = view[3]
        with self.assertRaises(IndexError):
            _ = view[-4]

    def test_live_routes_exclude_missing_adapters(self):
        caps, sensitivity = frozenset({"propose_rtl_links"}), frozenset({"internal"})
        astra = ProviderSpec("ASTRA", "astra", caps, 850000, sensitivity)
        other = ProviderSpec("MODEL-B", "other", caps, 524288, sensitivity)
        state = SimpleNamespace(task_providers=(astra, other), task_adapters={"MODEL-B": object()})
        from threading import Lock
        state.provider_load_lock = Lock()
        state.provider_load = {}
        router = TaskRouter()
        def task(size):
            return TaskRequest("TASK-ONE", "propose_rtl_links", "IP-ONE", "snap", "default",
                (ContextSlice("ART-RTL", "RANGE-ONE", 0, size, "a" * 64),), external_allowed=True)
        providers = State.routing_providers(state)
        self.assertEqual(providers, (other,))
        self.assertEqual(router.plan(task(1000), providers, external_send_enabled=True).assignments[0].provider_id,
                         "MODEL-B")
        large = router.plan(task(1_100_000), providers, external_send_enabled=True)
        self.assertEqual(large.status, "incomplete_search")
        self.assertFalse(large.assignments)
        state.task_adapters = {"ASTRA": object()}
        self.assertEqual(State.routing_providers(state), (astra,))
        state.task_adapters = {}
        self.assertEqual(State.routing_providers(state), (astra, other))  # offline preview

    def test_partitions_survive_new_source_instance_and_rebuild_if_corrupt(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "rtl.sv"
            path.write_bytes(b"module top; assign x = y; endmodule\n")
            cache = root / "cache"
            cache.mkdir()
            def model():
                return SimpleNamespace(root=root, records={
                    "ART-RTL": dict(id="ART-RTL", kind="Artifact", artifactKind="rtl"),
                    "REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                                    applicability=dict(profiles=["default"]))},
                    sources={"ART-RTL": task_router.source_index.Source(path, task_router.source_index.version(path.stat()))},
                    sv_indexes={"ART-RTL": SimpleNamespace(parseLevel="L1", nodes=[])},
                    sv_unit_ranges={}, config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default")
            with patch.object(task_router.source_index, "cache_dir", return_value=cache), patch.object(
                    task_router, "rtl_context_slices", wraps=task_router.rtl_context_slices) as partition:
                first, _ = prepare_rtl_task(model(), "ART-RTL", "TASK-ONE", ["REQ-ONE"], max_slice_bytes=16)
                second, _ = prepare_rtl_task(model(), "ART-RTL", "TASK-TWO", ["REQ-ONE"], max_slice_bytes=16)
                self.assertEqual(partition.call_count, 1)
                self.assertEqual(first.slices, second.slices)
                with closing(sqlite3.connect(cache / "rtl-partitions-v1.sqlite")) as db:
                    with db:
                        db.execute("UPDATE partitions SET data=?", (b"corrupt",))
                third, _ = prepare_rtl_task(model(), "ART-RTL", "TASK-THREE", ["REQ-ONE"], max_slice_bytes=16)
                self.assertEqual(partition.call_count, 2)
                self.assertEqual(first.slices, third.slices)
                wider, _ = prepare_rtl_task(model(), "ART-RTL", "TASK-FOUR", ["REQ-ONE"], max_slice_bytes=32)
                self.assertEqual(partition.call_count, 3)
                self.assertNotEqual(first.slices, wider.slices)
                path.write_bytes(b"module top; assign x = z; endmodule\n")
                changed, _ = prepare_rtl_task(model(), "ART-RTL", "TASK-FIVE", ["REQ-ONE"], max_slice_bytes=16)
                self.assertEqual(partition.call_count, 4)
                self.assertNotEqual(first.slices, changed.slices)

    def test_reordered_sources_reuse_partitions_with_task_local_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources = {}
            for artifact in ("ART-A", "ART-B"):
                path = Path(tmp) / (artifact + ".sv")
                path.write_bytes(b"module top; endmodule\n")
                sources[artifact] = open_source(path)
            model = SimpleNamespace(
                records={**{key: dict(id=key, kind="Artifact", artifactKind="rtl") for key in sources},
                         "REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                                         applicability=dict(profiles=["default"]))},
                sources=sources, sv_indexes={key: SimpleNamespace(parseLevel="L1", nodes=[]) for key in sources},
                sv_unit_ranges={}, config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default")
            with patch.object(task_router, "rtl_context_slices", wraps=task_router.rtl_context_slices) as partition, \
                    patch.object(task_router, '_rekey_rtl_context', wraps=task_router._rekey_rtl_context) as rekey:
                first, _ = prepare_rtl_task(model, ["ART-A", "ART-B"], "TASK-ONE", ["REQ-ONE"], max_slice_bytes=16)
                second, _ = prepare_rtl_task(model, ["ART-B", "ART-A"], "TASK-TWO", ["REQ-ONE"], max_slice_bytes=16)
                repeated, _ = prepare_rtl_task(model, ["ART-A", "ART-B"], "TASK-THREE", ["REQ-ONE"], max_slice_bytes=16)
            self.assertEqual(partition.call_count, 2)
            self.assertEqual(rekey.call_count, 2)
            self.assertEqual(first.slices, repeated.slices)
            for request, order in ((first, ("ART-A", "ART-B")), (second, ("ART-B", "ART-A"))):
                for index, artifact in enumerate(order, 1):
                    refs = [r for r in request.slices if r.artifact_id == artifact]
                    self.assertTrue(refs)
                    self.assertTrue(all(r.range_id.startswith(f"RTL-{index}-") for r in refs))
            self.assertEqual([r.digest for r in first.slices if r.artifact_id == "ART-A"],
                             [r.digest for r in second.slices if r.artifact_id == "ART-A"])

    def test_concurrent_partition_is_shared_and_failure_can_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(b"module top; endmodule\n")
            source = open_source(path)
            entered, waiting, release = Event(), Event(), Event()
            calls = []

            class ObservedFuture(Future):
                def result(self, timeout=None):
                    waiting.set()
                    return super().result(timeout)

            def build():
                calls.append(1)
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
                raise ValueError("partition failed")

            with patch.object(task_router, "Future", ObservedFuture):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(task_router._cached_rtl_context, source, "ART-RTL", 100, "RTL", build)
                    self.assertTrue(entered.wait(3))
                    second = pool.submit(task_router._cached_rtl_context, source, "ART-RTL", 100, "RTL", build)
                    try:
                        self.assertTrue(waiting.wait(3))
                    finally:
                        release.set()
                    for result in (first, second):
                        with self.assertRaisesRegex(ValueError, "partition failed"):
                            result.result(timeout=3)
            self.assertEqual(len(calls), 1)
            value = task_router.ContextSliceSet((), 0, 0, True)
            self.assertIs(task_router._cached_rtl_context(source, "ART-RTL", 100, "RTL", lambda: value), value)

    def test_large_file_routes_without_full_ast(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "large.sv"
            path.write_bytes((b"//" + b"x" * 1021 + b"\n") * 8193 +
                b"".join(f"module m{i}; endmodule\n".encode() for i in range(1000)))
            source = open_source(path)
            model = SimpleNamespace(
                records={"ART-RTL": dict(id="ART-RTL", kind="Artifact", artifactKind="rtl"),
                         "REQ-ONE": dict(kind="Requirement", title="One", statement="Check",
                                         applicability=dict(profiles=["default"], condition="all"))},
                sources={"ART-RTL": source}, sv_indexes={}, sv_unit_ranges={},
                config={"projectId": "IP-ONE"}, snapshot_id="snap", profile="default")
            with (patch("sv_adapter.parse", side_effect=AssertionError("full AST must not run")),
                  patch.object(task_router, "rtl_unit_context_slices",
                               wraps=task_router.rtl_unit_context_slices) as partition):
                request, context = prepare_rtl_task(model, "ART-RTL", "TASK-ONE", ["REQ-ONE"],
                                                    max_slice_bytes=65536)
                _, again = prepare_rtl_task(model, "ART-RTL", "TASK-TWO", ["REQ-ONE"],
                                            max_slice_bytes=65536)
                self.assertEqual(partition.call_count, 1)
            self.assertTrue(context.complete)
            self.assertEqual(context.strategy, "lexical_module_packed")
            self.assertEqual(context.slices[-1].end_byte, source.stamp[2])
            self.assertLess(len(context.slices), 200)
            self.assertEqual(context.slices[0].start_byte, 0)
            self.assertTrue(all(a.end_byte == b.start_byte
                                for a, b in zip(context.slices, context.slices[1:])))
            self.assertEqual(context.slices, again.slices)
            astra = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}),
                                 2 * 1024**2, frozenset({"internal"}), is_local=True)
            other = ProviderSpec("OTHER", "Other", frozenset({"propose_rtl_links"}),
                                 2 * 1024**2, frozenset({"internal"}), is_local=True)
            plan = TaskRouter().plan(request, [astra, other])
            self.assertEqual(plan.status, "queued")
            self.assertEqual({a.provider_id for a in plan.assignments}, {"ASTRA"})
            self.assertEqual(TaskRouter().plan(request, [other]).status, "incomplete_search")
            with path.open("ab") as stream:
                stream.write(b"// changed\n")
            with self.assertRaises(Changed):
                prepare_rtl_task(model, "ART-RTL", "TASK-THREE", ["REQ-ONE"],
                                 max_slice_bytes=65536)


if __name__ == "__main__":
    unittest.main()
