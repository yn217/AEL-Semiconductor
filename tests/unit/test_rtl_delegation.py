from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from source_index import open_source
from task_router import ContextSlice, ProviderSpec, TaskRequest, TaskRouter, prepare_rtl_task
from serve import order_rtl_proposals


class RtlDelegationTest(unittest.TestCase):
    def test_preparation_keeps_unresolved_file_scope_compact(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "unknown.sv"
            path.write_bytes(b"// unknown source\n" * 70000)
            source = open_source(path)
            model = SimpleNamespace(records={
                "RTL-A": dict(id="RTL-A", kind="Artifact", artifactKind="rtl"),
                "REQ-A": dict(kind="Requirement", title="unknown", statement="unknown",
                              applicability=dict(profiles=["default"]))},
                sources={"RTL-A": source}, sv_indexes={}, sv_unit_ranges={},
                config={"projectId": "IP-A"}, snapshot_id="snap", profile="default")
            with patch("task_router._rtl_planning_units", return_value={}), \
                 patch("task_router.large_rtl_search_hints", return_value=()), \
                 patch("task_router.selected_module_dependency_hints", return_value=()):
                task, _ = prepare_rtl_task(model, "RTL-A", "TASK-A", ["REQ-A"], max_slice_bytes=16384)
            self.assertEqual(task.heavy_artifacts, frozenset({"RTL-A"}))
            self.assertEqual(task.heavy_ranges, frozenset())
            caps, sensitivity = frozenset({task.kind}), frozenset({"internal"})
            providers = [ProviderSpec("ASTRA", "large", caps, 100000, sensitivity, is_local=True),
                         ProviderSpec("MODEL-B", "small", caps, 100000, sensitivity, is_local=True)]
            plan = TaskRouter().plan(task, providers)
            self.assertEqual(plan.status, "queued")
            self.assertEqual({a.provider_id for a in plan.assignments}, {"ASTRA"})

    def test_unknown_large_file_routes_to_astra_without_per_range_scope(self):
        import serve
        digest = "a" * 64
        refs = tuple(ContextSlice(artifact, f"R-{i}", i * 60, (i + 1) * 60, digest)
                     for artifact in ("RTL-UNKNOWN", "RTL-KNOWN") for i in range(3))
        task = TaskRequest("TASK-A", "propose_rtl_links", "IP-A", "snap", "default", refs,
                           heavy_ranges=frozenset({("RTL-KNOWN", "R-1")}),
                           heavy_artifacts=frozenset({"RTL-UNKNOWN"}))
        caps, sensitivity = frozenset({task.kind}), frozenset({"internal"})
        providers = [ProviderSpec("ASTRA", "large", caps, 1000, sensitivity, is_local=True),
                     ProviderSpec("MODEL-B", "small", caps, 1000, sensitivity, is_local=True)]
        router = TaskRouter(large_context_threshold=100, envelope_reserve=0)
        plan = router.plan(task, providers)
        routes = {(r.artifact_id, r.range_id): a.provider_id for a in plan.assignments for r in a.slices}
        self.assertTrue(all(routes[("RTL-UNKNOWN", f"R-{i}")] == "ASTRA" for i in range(3)))
        self.assertEqual(routes[("RTL-KNOWN", "R-1")], "ASTRA")
        self.assertEqual(routes[("RTL-KNOWN", "R-0")], "MODEL-B")
        encoded = serve._serialize_task_plan(task, plan)
        self.assertEqual(encoded["task"]["heavyIndices"], [4])
        self.assertEqual(encoded["task"]["heavyArtifacts"], ["RTL-UNKNOWN"])
        self.assertEqual("".join(serve._iter_task_plan_json(task, plan)),
                         json.dumps(encoded, ensure_ascii=False, separators=(",", ":")))
        restored, restored_plan = serve._deserialize_task_plan(encoded)
        self.assertEqual(restored, task)
        self.assertEqual(restored_plan, plan)
        self.assertNotEqual(task.digest, replace(task, heavy_artifacts=frozenset()).digest)
        with self.assertRaises(ValueError):
            replace(task, heavy_artifacts=frozenset({"UNKNOWN"}))

    def test_proposals_follow_task_order_after_provider_grouping(self):
        refs = [SimpleNamespace(artifact_id=a, range_id=r) for a, r in
                [("RTL-A", "R-1"), ("RTL-B", "R-1"), ("RTL-A", "R-2")]]
        def proposal(artifact, rid):
            return {"to": {"id": artifact}, "extensions": {"rangeId": rid}}
        proposals = [proposal("RTL-A", "R-1"), proposal("RTL-A", "R-2"), proposal("RTL-B", "R-1")]
        order_rtl_proposals(proposals, refs)
        self.assertEqual([(p["to"]["id"], p["extensions"]["rangeId"]) for p in proposals],
                         [("RTL-A", "R-1"), ("RTL-B", "R-1"), ("RTL-A", "R-2")])

    def test_prepared_large_source_keeps_relevant_ranges_on_astra(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            with path.open("wb") as stream:
                stream.write(b"module target_signal; assign x = y; endmodule\n")
                for i in range(1200):
                    stream.write(f"module other_{i};\n".encode() + b"// filler " +
                                 b"x" * 1000 + b"\nendmodule\n")
            source = open_source(path)
            model = SimpleNamespace(records={
                "RTL-A": dict(id="RTL-A", kind="Artifact", artifactKind="rtl"),
                "REQ-A": dict(kind="Requirement", title="target_signal", statement="target_signal",
                              applicability=dict(profiles=["default"]))},
                sources={"RTL-A": source}, sv_indexes={}, sv_unit_ranges={},
                config={"projectId": "IP-A"}, snapshot_id="snap", profile="default")
            task, context = prepare_rtl_task(model, "RTL-A", "TASK-A", ["REQ-A"], max_slice_bytes=16384)
            repeated, _ = prepare_rtl_task(model, "RTL-A", "TASK-A", ["REQ-A"], max_slice_bytes=16384)
            self.assertTrue(context.complete)
            self.assertEqual(task.digest, repeated.digest)
            self.assertTrue(task.heavy_ranges)
            self.assertLess(len(task.heavy_ranges), len(task.slices))
            caps, sensitivity = frozenset({"propose_rtl_links"}), frozenset({"internal"})
            providers = [ProviderSpec("ASTRA", "large", caps, 1_000_000, sensitivity, is_local=True),
                         ProviderSpec("MODEL-B", "small", caps, 500_000, sensitivity, is_local=True)]
            plan = TaskRouter().plan(task, providers)
            self.assertEqual(plan.status, "queued")
            routed = {(r.artifact_id, r.range_id): a.provider_id for a in plan.assignments for r in a.slices}
            self.assertEqual(len(routed), len(task.slices))
            self.assertTrue(all(routed[key] == "ASTRA" for key in task.heavy_ranges))
            self.assertIn("MODEL-B", routed.values())

    def test_large_file_delegates_only_noncritical_ranges(self):
        digest = sha256(b"x").hexdigest()
        refs = tuple(ContextSlice("RTL-A", f"R-{i}", i * 60, (i + 1) * 60, digest)
                     for i in range(3))
        task = TaskRequest("TASK-A", "propose_rtl_links", "IP-A", "snap", "default",
                           refs, external_allowed=True,
                           heavy_ranges=frozenset({("RTL-A", "R-1")}))
        caps, sensitivity = frozenset({"propose_rtl_links"}), frozenset({"internal"})
        astra = ProviderSpec("ASTRA", "large", caps, 1000, sensitivity, priority=100)
        other = ProviderSpec("MODEL-B", "small", caps, 1000, sensitivity, priority=1)
        router = TaskRouter(large_context_threshold=100, envelope_reserve=0)
        plan = router.plan(task, [astra, other], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual([(a.provider_id, [r.range_id for r in a.slices]) for a in plan.assignments],
                         [("MODEL-B", ["R-0", "R-2"]), ("ASTRA", ["R-1"])])
        partial = router.plan(task, [other], external_send_enabled=True)
        self.assertEqual(partial.status, "incomplete_search")
        self.assertEqual([r.range_id for r in partial.unprocessed], ["R-1"])
        self.assertNotEqual(task.digest, replace(task, heavy_ranges=frozenset()).digest)
        with self.assertRaises(ValueError):
            replace(task, heavy_ranges=frozenset({("RTL-A", "UNKNOWN")}))
        import serve
        encoded = serve._serialize_task_plan(task, plan)
        self.assertEqual("".join(serve._iter_task_plan_json(task, plan)),
                         json.dumps(encoded, ensure_ascii=False, separators=(",", ":")))
        restored, restored_plan = serve._deserialize_task_plan(encoded)
        self.assertEqual(restored, task)
        self.assertEqual(restored_plan, plan)
        encoded["task"]["heavyIndices"] = []
        with self.assertRaises(ValueError):
            serve._deserialize_task_plan(encoded)

    def test_alternating_scopes_batch_without_fragmentation(self):
        refs = tuple(ContextSlice("RTL-A", f"R-{i}", i * 10, (i + 1) * 10, "a" * 64)
                     for i in range(1000))
        task = TaskRequest("TASK-A", "propose_rtl_links", "IP-A", "snap", "default", refs,
            external_allowed=True, heavy_ranges=frozenset(("RTL-A", r.range_id) for r in refs[::2]))
        caps, sensitivity = frozenset({"propose_rtl_links"}), frozenset({"internal"})
        providers = [ProviderSpec("ASTRA", "large", caps, 10_000, sensitivity, is_local=True),
                     ProviderSpec("MODEL-B", "small", caps, 10_000, sensitivity, is_local=True)]
        plan = TaskRouter(large_context_threshold=100, envelope_reserve=0).plan(task, providers)
        self.assertEqual(len(plan.assignments), 2)
        self.assertEqual(plan.assignments[0].slices, refs[::2])
        self.assertEqual(plan.assignments[1].slices, refs[1::2])

    def test_unknown_scope_keeps_large_file_on_astra(self):
        ref = ContextSlice("RTL-A", "R-0", 0, 200, sha256(b"x").hexdigest())
        task = TaskRequest("TASK-A", "propose_rtl_links", "IP-A", "snap", "default",
                           (ref,), external_allowed=True)
        other = ProviderSpec("MODEL-B", "small", frozenset({"propose_rtl_links"}),
                             1000, frozenset({"internal"}))
        plan = TaskRouter(large_context_threshold=100, envelope_reserve=0).plan(
            task, [other], external_send_enabled=True)
        self.assertEqual(plan.status, "incomplete_search")
        self.assertEqual(plan.unprocessed, (ref,))
