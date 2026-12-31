"""Routing policy reserves large contexts for Astra and delegates fitting slices."""
import unittest
import json
from dataclasses import replace
from pathlib import Path
from hashlib import sha256
from types import SimpleNamespace
import sys
import tempfile
import threading
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from task_router import ContextSlice, ProviderSpec, TaskRequest, TaskRouter
from source_index import open_source
from task_router import (prepare_rtl_task, rtl_context_slices, source_context_slices,
                         execute_assignment, validate_rtl_response, prepare_pattern_task,
                         execute_pattern_assignment, prepare_checkpoint_link_task,
                         execute_checkpoint_link_assignment, sampled_source_context_slices)
from task_router import _span_excerpt, _existing_rtl_anchors, _slice_identity_bytes
from model_loader import load

# Explicit test-only approval for the in-memory adapter. Production dispatch
# still requires its own approved policy.
from ai_policy_gate import policy_digest

def approved_test_policy():
    policy = dict(approved=True, approvedBy="test-fixture", requiredObligationIds=["R1"],
                  obligations=[dict(id="R1", applicability="applies")])
    policy["policyDigest"] = policy_digest(policy)
    return policy



def part(name, size, *, artifact="ART-RTL", offset=0, digest="a"):
    return ContextSlice(artifact, name, offset, offset + size, digest * 64)


def task(kind, slices, *, allowed=True, sensitivity="internal"):
    return TaskRequest("TASK-01", kind, "IP-FIFO", "b" * 64, "DEFAULT",
                       tuple(slices), sensitivity, allowed)


class RouterTests(unittest.TestCase):
    def test_invalid_source_size_never_routes_to_ordinary_provider(self):
        for kind, metadata in (
                ("propose_checkpoint_links", b'{}'),
                ("propose_checkpoint_links", b'{"sourceBytes":"2000000"}'),
                ("propose_checkpoint_links", b'{"sourceBytes":true}'),
                ("review_change_impact", b'{"changedSourceBytes":[1,-2]}'),
                ("review_change_impact", b'{"changedSourceBytes":[1,"large"]}'),
                ("review_change_impact", b'not json')):
            with self.subTest(kind=kind, metadata=metadata):
                request = TaskRequest("TASK-SIZE", kind, "IP-FIFO", "b" * 64, "default",
                                      (part("R-1", 100),), preamble=metadata)
                provider = ProviderSpec("MODEL-B", "B", frozenset({kind}), 10000,
                                        frozenset({"internal"}), is_local=True)
                plan = TaskRouter(envelope_reserve=0).plan(request, [provider])
                self.assertEqual(plan.status, "incomplete_search")
                self.assertEqual(plan.assignments, ())
                self.assertEqual(plan.unprocessed, request.slices)

    def test_artifact_load_summary_preserves_unassigned_bytes(self):
        caps, sensitivity = frozenset({"propose_rtl_links"}), frozenset({"internal"})
        provider = ProviderSpec("MODEL-B", "B", caps, 800, sensitivity)
        refs = [part("R-1", 100, artifact="ART-SMALL"), part("R-2", 1500, artifact="ART-LARGE")]
        plan = TaskRouter(large_context_threshold=1000, envelope_reserve=0).plan(
            task("propose_rtl_links", refs), [provider], external_send_enabled=True)
        files = {item["artifactId"]: item for item in plan.artifact_provider_loads}
        self.assertEqual(files["ART-SMALL"]["providers"],
                         (dict(providerId="MODEL-B", modelId="B", sourceBytes=100, rangeCount=1),))
        self.assertEqual(files["ART-LARGE"]["unprocessedBytes"], 1500)
        self.assertEqual(files["ART-LARGE"]["providers"], ())
        self.assertIs(plan.artifact_provider_loads, plan.artifact_provider_loads)

    def test_independent_rtl_batches_balance_equivalent_models(self):
        caps, sensitivity = frozenset({"propose_rtl_links"}), frozenset({"internal"})
        providers = [ProviderSpec(name, name, caps, 250, sensitivity, max_concurrent_requests=2)
                     for name in ("MODEL-B", "MODEL-C", "ASTRA")]
        refs = [part(f"RTL-{i}", 100, artifact=f"ART-{i}") for i in range(8)]
        router = TaskRouter(large_context_threshold=2000, envelope_reserve=0)
        request = task("propose_rtl_links", refs)
        plan = router.plan(request, providers, external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual([a.provider_id for a in plan.assignments],
                         ["MODEL-B", "MODEL-C", "MODEL-B", "MODEL-C"])
        self.assertEqual([r for a in plan.assignments for r in a.slices],
                         refs)
        self.assertEqual(router.plan(request, list(reversed(providers)), external_send_enabled=True), plan)

    def test_repeated_window_sizes_preserve_provider_capacity_and_priority(self):
        caps = frozenset({"propose_rtl_links"})
        sensitivity = frozenset({"internal"})
        providers = [
            ProviderSpec("MODEL-B", "B", caps, 300, sensitivity, priority=100, in_flight=2),
            ProviderSpec("MODEL-C", "C", caps, 150, sensitivity, in_flight=0),
            ProviderSpec("ASTRA", "A", caps, 1000, sensitivity),
        ]
        refs = [part(f"R-{i}", size, artifact=f"ART-{i}")
                for i, size in enumerate([100, 200, 100, 200] * 100)]
        plan = TaskRouter(large_context_threshold=2000, envelope_reserve=0).plan(
            task("propose_rtl_links", refs), providers, external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        routed = {ref.range_id: assignment.provider_id
                  for assignment in plan.assignments for ref in assignment.slices}
        self.assertTrue(all(routed[r.range_id] == ("MODEL-C" if i == 0 else "MODEL-B")
                            for i, r in enumerate(refs)))

    def test_requirement_extraction_routes_independent_windows(self):
        router = TaskRouter(large_context_threshold=1000, envelope_reserve=0)
        caps, sensitivity = frozenset({"extract_requirement"}), frozenset({"internal"})
        secondary = ProviderSpec("MODEL-B", "B", caps, 10000, sensitivity)
        astra = ProviderSpec("ASTRA", "A", caps, 10000, sensitivity)
        request = task("extract_requirement", [part("SPEC-1", 600), part("SPEC-2", 600, offset=600),
                                              part("SPEC-3", 1200, offset=1200)])
        plan = router.plan(request, [astra, secondary], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual([(a.provider_id, [s.range_id for s in a.slices]) for a in plan.assignments],
                         [("MODEL-B", ["SPEC-1"]), ("MODEL-B", ["SPEC-2"]), ("ASTRA", ["SPEC-3"])])
        partial = router.plan(request, [secondary], external_send_enabled=True)
        self.assertEqual(partial.status, "incomplete_search")
        self.assertEqual([s.range_id for s in partial.unprocessed], ["SPEC-3"])

    def test_ordinary_work_prefers_available_secondary_provider(self):
        router = TaskRouter(envelope_reserve=0)
        busy = ProviderSpec("MODEL-B", "B", frozenset({"propose_pattern"}), 10000,
                            frozenset({"internal"}), priority=100, in_flight=2)
        free = ProviderSpec("MODEL-C", "C", busy.capabilities, 10000, busy.allowed_sensitivity)
        plan = router.plan(task("propose_pattern", [part("R-1", 100)]), [busy, free],
                           external_send_enabled=True)
        self.assertEqual(plan.assignments[0].provider_id, "MODEL-C")

    def test_planning_cancellation_interrupts_large_slice_loop(self):
        from source_index import IndexCancelled
        class CancelDuringPlanning:
            calls = 0
            def is_set(self):
                self.calls += 1
                return self.calls >= 3
        refs = [part(f"SPEC-{i:08d}", 1, offset=i) for i in range(4096)]
        request = task("extract_requirement", refs)
        provider = ProviderSpec("ASTRA", "Fixture", frozenset({"extract_requirement"}), 1_000_000,
                                frozenset({"internal"}), is_local=True)
        with self.assertRaises(IndexCancelled):
            request.prepare_digest(CancelDuringPlanning())
        self.assertNotIn("digest", request.__dict__)
        request.prepare_digest()
        with self.assertRaises(IndexCancelled):
            TaskRouter().plan(request, [provider], cancel_event=CancelDuringPlanning())
        event = threading.Event(); event.set()
        with self.assertRaises(IndexCancelled):
            TaskRouter().plan(request, [provider], cancel_event=event)

    def test_range_identity_hash_does_not_accept_changed_content(self):
        ref = part("RTL-1", 100)
        changed = replace(ref, digest="b" * 64)
        self.assertEqual(hash(ref), hash(changed))
        self.assertNotEqual(ref, changed)
        self.assertNotIn(changed, frozenset({ref}))

    def test_range_uniqueness_is_scoped_to_artifact(self):
        first = part("RTL-1", 100)
        second = replace(first, artifact_id="ART-OTHER")
        task = TaskRequest("TASK-A", "propose_rtl_links", "IP-A", "snap", "default", (first, second))
        self.assertEqual(len(task.slices), 2)
        with self.assertRaises(ValueError):
            replace(task, slices=(first, replace(first, digest="b" * 64)))
        with self.assertRaises(ValueError):
            replace(task, heavy_ranges=frozenset({1}))
        with self.assertRaises(ValueError):
            replace(task, heavy_ranges=frozenset({("ART-OTHER", "UNKNOWN")}))

    def test_fast_range_encoding_matches_json_contract(self):
        for first, last in ((None, None), (1, 1), (123, 100000)):
            ref = ContextSlice("ART-RTL", "RTL-12", 123, 98765, "a" * 64,
                               first, last, 42)
            identity = dict(artifactId=ref.artifact_id, rangeId=ref.range_id,
                            startByte=ref.start_byte, endByte=ref.end_byte,
                            startLine=first, endLine=last, digest=ref.digest)
            self.assertEqual(_slice_identity_bytes(ref),
                             json.dumps(identity, sort_keys=True, separators=(",", ":")).encode())
            metadata = dict(identity, text="")
            self.assertEqual(ref.planning_bytes, 42 + len(json.dumps(metadata, ensure_ascii=False).encode()) + 1)
        with self.assertRaises(ValueError):
            ContextSlice("ART-RTL", "RTL-12", 0, 1, "a" * 64, True, True)

    def test_routing_accounts_for_serialized_structured_preamble(self):
        import json
        preamble = json.dumps({"requirements": list(range(10_000))}, separators=(",", ":")).encode()
        request = replace(task("propose_rtl_links", [part("RTL-1", 100)]), preamble=preamble)
        serialized = len(json.dumps(json.loads(preamble), ensure_ascii=False).encode())
        self.assertEqual(request.serialized_preamble_bytes, serialized)
        provider = ProviderSpec("ASTRA", "Astra", frozenset({"propose_rtl_links"}),
                                len(preamble) + 200, frozenset({"internal"}), is_local=True)
        self.assertLess(provider.max_input_bytes, serialized)
        plan = TaskRouter(envelope_reserve=0).plan(request, [provider])
        self.assertFalse(plan.assignments)
        self.assertEqual(plan.status, "needs_input")

    def test_rtl_plan_rejects_excessive_ranges_before_scanning(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rtl.sv"
            path.write_bytes(b"x" * 100)
            source = open_source(path)
            model = SimpleNamespace(records={"ART-RTL": {"id": "ART-RTL", "kind": "Artifact", "artifactKind": "rtl"}},
                                    sources={"ART-RTL": source})
            with patch("task_router.MAX_RTL_PLAN_RANGES", 3):
                with self.assertRaisesRegex(ValueError, "range limit"):
                    prepare_rtl_task(model, "ART-RTL", "TASK-1", [], max_slice_bytes=10)
            with self.assertRaisesRegex(ValueError, "range limit"):
                source_context_slices("ART-RTL", source, max_slice_bytes=10, max_ranges=3)
            for invalid in (-1, False, 3.5):
                with self.subTest(max_ranges=invalid), self.assertRaisesRegex(ValueError, "nonnegative integer"):
                    source_context_slices("ART-RTL", source, max_ranges=invalid)

    def test_rtl_scan_and_partition_observe_cancellation(self):
        from threading import Event
        from source_index import IndexCancelled
        from sv_adapter import module_units
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rtl.sv"
            path.write_text("module example;\nendmodule\n", encoding="utf8")
            source = open_source(path)
            cancel = Event()
            cancel.set()
            with self.assertRaises(IndexCancelled):
                module_units(source, cancel_event=cancel)
            with self.assertRaises(IndexCancelled):
                source_context_slices("ART-RTL", source, cancel_event=cancel)

            empty = Path(folder) / "empty.sv"
            empty.touch()
            with self.assertRaises(IndexCancelled):
                source_context_slices("ART-RTL", open_source(empty), cancel_event=cancel)

            cancel.clear()
            checks = iter((lambda: None, cancel.set))
            with patch.object(source, "check", side_effect=lambda stream: next(checks)()):
                with self.assertRaises(IndexCancelled):
                    source_context_slices("ART-RTL", source, cancel_event=cancel)

    def test_rtl_anchor_lookup_is_shared_per_snapshot(self):
        class CountedAnchors(list):
            scans = 0

            def __iter__(self):
                self.scans += 1
                return super().__iter__()

        anchors = CountedAnchors([
            {"id": "ANC-1", "artifact": "ART-RTL", "lifecycle": "draft"},
            {"id": "ANC-2", "artifact": "ART-RTL", "lifecycle": "deprecated"},
        ])
        span = {"startLine": 2, "startColumn": 1, "endLine": 2, "endColumn": 4}
        model = SimpleNamespace(by_kind={"Anchor": anchors}, anchor_spans={"ANC-1": span, "ANC-2": span},
                                resolved={"ANC-1", "ANC-2"})
        first = _existing_rtl_anchors(model)
        for _ in range(20):
            self.assertIs(_existing_rtl_anchors(model), first)
        self.assertEqual(anchors.scans, 1)
        self.assertEqual(first[("ART-RTL", (2, 1, 2, 4))]["id"], "ANC-1")
        other = SimpleNamespace(by_kind={"Anchor": []}, anchor_spans={}, resolved=set())
        self.assertEqual(_existing_rtl_anchors(other), {})

    def test_anchor_excerpt_bounds_long_multiline_and_utf8(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "spec.md"
            path.write_text("αβ\n" * 300 + "終", encoding="utf8")
            source = open_source(path)
            span = {"startLine": 1, "startColumn": 1, "endLine": 301, "endColumn": 2}
            excerpt, truncated = _span_excerpt(source, span, max_bytes=6)
            self.assertEqual(excerpt, "αβ\n")
            self.assertTrue(truncated)
            short = {"startLine": 1, "startColumn": 1, "endLine": 1, "endColumn": 3}
            self.assertEqual(_span_excerpt(source, short), ("αβ", False))

    def setUp(self):
        self.router = TaskRouter(large_context_threshold=1_000_000, envelope_reserve=0)
        self.astra = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                  800_000, frozenset({"internal"}), priority=10)
        self.general = ProviderSpec("MODEL-B", "Model-B", frozenset({
            "propose_rtl_links", "propose_pattern", "review_conflict"}),
            2_000_000, frozenset({"internal"}))

    def test_repeated_assignment_validation_reuses_task_and_plan_indexes(self):
        class CountedTuple(tuple):
            scans = 0

            def __iter__(self):
                type(self).scans += 1
                return super().__iter__()

        slices = CountedTuple(part(f"RTL-{i}", 600_000, offset=i * 600_000) for i in range(20))
        request = task("propose_rtl_links", slices)
        request = replace(request, slices=slices)
        plan = self.router.plan(request, [self.astra], external_send_enabled=True)
        assignments = CountedTuple(plan.assignments)
        plan = replace(plan, assignments=assignments)
        self.assertTrue(plan.contains_assignment(assignments[0]))
        self.assertIn(slices[0], request.slice_set)
        digest = request.digest
        CountedTuple.scans = 0
        for assignment in assignments[:3]:
            self.assertTrue(plan.contains_assignment(assignment))
            self.assertTrue(all(ref in request.slice_set for ref in assignment.slices))
            self.assertEqual(request.digest, digest)
        self.assertEqual(CountedTuple.scans, 0)
        self.assertFalse(plan.contains_assignment(replace(assignments[0], provider_id="OTHER")))

    def test_dense_slice_positions_validate_full_identity_without_full_set(self):
        refs = tuple(part(f"RTL-{i:08d}", 4, artifact=artifact, offset=i*4)
                     for artifact in ("ART-A", "ART-B") for i in range(2500))
        request = task("propose_rtl_links", tuple(reversed(refs)))
        self.assertTrue(request.contains_slices((refs[0], refs[2499], refs[2500])))
        self.assertNotIn("slice_set", request.__dict__)
        for forged in (replace(refs[0], digest="b"*64), replace(refs[0], start_byte=1),
                       replace(refs[0], artifact_id="ART-X"), replace(refs[0], range_id="OTHER-00000000"),
                       replace(refs[0], range_id="RTL-00009999")):
            self.assertFalse(request.contains_slices((forged,)))
        sparse = replace(request, slices=(*refs[:-1], replace(refs[-1], range_id="RTL-99999999")))
        self.assertTrue(sparse.contains_slices((sparse.slices[-1],)))
        self.assertIsNone(sparse._dense_slice_index)

    def test_sorted_named_ranges_validate_without_full_slice_set(self):
        refs = tuple(part(f"R-A{i:06d}", 4, offset=i*4) for i in range(5000))
        request = task("propose_rtl_links", refs)
        self.assertTrue(request.contains_slices((refs[0], refs[2500], refs[-1])))
        self.assertFalse(request.contains_slices((replace(refs[2500], digest="b"*64),)))
        self.assertFalse(request.contains_slices((replace(refs[2500], artifact_id="ART-X"),)))
        self.assertFalse(request.contains_slices((replace(refs[2500], range_id="R-MISSING"),)))
        self.assertNotIn("slice_set", request.__dict__)

    def test_large_rtl_is_split_across_astra_batches(self):
        request = task("propose_rtl_links", [part("AST-N1", 600_000), part("AST-N2", 600_000)])
        plan = self.router.plan(request, [self.general, self.astra], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual([x.provider_id for x in plan.assignments], ["ASTRA", "ASTRA"])
        self.assertEqual([x.context_bytes for x in plan.assignments], [600_000, 600_000])
        self.assertTrue(all(len(x.input_digest) == 64 for x in plan.assignments))

    def test_small_rtl_prefers_capable_general_provider(self):
        request = task("propose_rtl_links", [part("AST-N1", 100_000)])
        plan = self.router.plan(request, [self.astra, self.general], external_send_enabled=True)
        self.assertEqual(plan.assignments[0].provider_id, "MODEL-B")

    def test_independent_rtl_files_do_not_trigger_astra_by_combined_size(self):
        request = task("propose_rtl_links", [part("A", 600_000, artifact="ART-A"),
                                               part("B", 600_000, artifact="ART-B")])
        plan = self.router.plan(request, [self.astra, self.general], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertTrue(all(item.provider_id == "MODEL-B" for item in plan.assignments))

    def test_missing_astra_keeps_small_rtl_file_executable(self):
        request = task("propose_rtl_links", [part("A", 600_000, artifact="ART-A"),
                                               part("B", 600_000, artifact="ART-B"),
                                               part("C", 600_000, artifact="ART-B", offset=600_000)])
        plan = self.router.plan(request, [self.general], external_send_enabled=True)
        self.assertEqual(plan.status, "incomplete_search")
        self.assertEqual([s.range_id for a in plan.assignments for s in a.slices], ["A"])
        self.assertEqual([s.range_id for s in plan.unprocessed], ["B", "C"])

    def test_small_rtl_uses_astra_if_general_model_cannot_fit_ranges(self):
        request = task("propose_rtl_links", [part("RTL-UNIT", 100_000)])
        small_general = ProviderSpec("MODEL-B", "Model-B", frozenset({"propose_rtl_links"}),
                                     20_000, frozenset({"internal"}))
        plan = self.router.plan(request, [small_general, self.astra], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual(plan.assignments[0].provider_id, "ASTRA")

    def test_mixed_small_task_slices_delegate_fit_ranges_and_keep_large_range_on_astra(self):
        request = task("propose_rtl_links", [part("RTL-SMALL", 100_000), part("RTL-LARGE", 600_000)])
        secondary = ProviderSpec("MODEL-B", "Model-B", frozenset({"propose_rtl_links"}),
                                 300_000, frozenset({"internal"}), priority=10)
        astra = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                             800_000, frozenset({"internal"}), priority=100)
        plan = self.router.plan(request, [astra, secondary], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual([(item.provider_id, [part.range_id for part in item.slices])
                          for item in plan.assignments],
                         [("MODEL-B", ["RTL-SMALL"]), ("ASTRA", ["RTL-LARGE"])])
        loads = {item["providerId"]: item for item in plan.provider_loads}
        self.assertEqual(loads["MODEL-B"]["sourceBytes"], 100_000)
        self.assertEqual(loads["ASTRA"]["sourceBytes"], 600_000)
        self.assertEqual(loads["ASTRA"]["assignmentCount"], 1)
        self.assertEqual(loads["MODEL-B"]["rangeCount"], 1)
        self.assertIs(plan.provider_loads, plan.provider_loads)

    def test_independent_pattern_batches_delegate_when_general_model_fits(self):
        request = task("propose_pattern", [part("REQ-A", 600_000, artifact="REQ-1"),
                                            part("REQ-B", 500_000, artifact="REQ-2")])
        secondary = ProviderSpec("MODEL-B", "Model-B", frozenset({"propose_pattern"}),
                                 2_000_000, frozenset({"internal"}), priority=10)
        astra = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_pattern"}),
                             2_000_000, frozenset({"internal"}), priority=100)
        plan = self.router.plan(request, [secondary, astra], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual([item.provider_id for item in plan.assignments], ["MODEL-B", "MODEL-B"])
        self.assertEqual(self.router.plan(request, [secondary], external_send_enabled=True).status, "queued")

    def test_large_rtl_never_falls_back_when_astra_missing_or_too_small(self):
        request = task("propose_rtl_links", [part("AST-N1", 1_200_000)])
        missing = self.router.plan(request, [self.general], external_send_enabled=True)
        too_small = self.router.plan(request, [self.general, self.astra], external_send_enabled=True)
        self.assertEqual(missing.status, "incomplete_search")
        self.assertEqual(missing.assignments, ())
        self.assertEqual(missing.unprocessed, request.slices)
        self.assertEqual(too_small.status, "incomplete_search")
        self.assertEqual(too_small.assignments, ())
        self.assertEqual(too_small.unprocessed, request.slices)

    def test_incomplete_search_can_run_fitting_batches_and_keeps_remainder(self):
        router = TaskRouter(large_context_threshold=1, envelope_reserve=0)
        first_payload, second_payload = b"x" * 5, b"y" * 32
        request = TaskRequest("TASK-PARTIAL", "propose_rtl_links", "IP-FIFO", "snap", "default",
                              (ContextSlice("ART-RTL", "RTL-UNIT-1", 0, 5,
                                            sha256(first_payload).hexdigest()),
                               ContextSlice("ART-RTL", "RTL-UNIT-2", 0, 32,
                                            sha256(second_payload).hexdigest())),
                              external_allowed=True)
        provider = ProviderSpec("ASTRA", "Astra-Large", frozenset({"propose_rtl_links"}),
                                20, frozenset({"internal"}), priority=10)
        plan = router.plan(request, [provider], external_send_enabled=True)
        self.assertEqual(plan.status, "incomplete_search")
        self.assertEqual(len(plan.assignments), 1)
        self.assertEqual(plan.unprocessed, (request.slices[1],))
        materialized = router.materialize(request, plan, plan.assignments[0], lambda _: first_payload,
                                          external_send_enabled=True)
        self.assertEqual(materialized.contexts[0][1], first_payload)

    def test_non_rtl_task_routes_by_declared_capability(self):
        request = task("propose_pattern", [part("REQ-BUNDLE", 40_000, artifact="REQ-1")])
        plan = self.router.plan(request, [self.astra, self.general], external_send_enabled=True)
        self.assertEqual(plan.status, "queued")
        self.assertEqual(plan.assignments[0].provider_id, "MODEL-B")

    def test_external_send_is_off_by_default(self):
        request = task("propose_pattern", [part("REQ-BUNDLE", 40_000, artifact="REQ-1")])
        plan = self.router.plan(request, [self.general])
        self.assertEqual(plan.status, "needs_input")
        self.assertEqual(plan.assignments, ())
        self.assertEqual(plan.unprocessed, request.slices)
        # Configuration strings must never count as explicit permission.
        for switch, allowed in (("false", True), (True, "false"), (1, True)):
            with self.subTest(switch=switch, allowed=allowed):
                plan = self.router.plan(replace(request, external_allowed=allowed), [self.general],
                                        external_send_enabled=switch)
                self.assertEqual(plan.assignments, ())

    def test_sensitivity_must_be_explicitly_supported(self):
        request = task("propose_pattern", [part("REQ-BUNDLE", 40_000, artifact="REQ-1")],
                       sensitivity="restricted")
        plan = self.router.plan(request, [self.general], external_send_enabled=True)
        self.assertEqual(plan.status, "needs_input")

    def test_invalid_span_and_digest_are_rejected(self):
        with self.assertRaises(ValueError):
            part("AST-N1", 0)
        with self.assertRaises(ValueError):
            ContextSlice("ART-RTL", "AST-N1", 0, 10, "not-a-digest")
        self.assertEqual(task("propose_rtl_links", [part("AST-N1", 1)]).profile_id, "DEFAULT")
        self.assertEqual(TaskRequest("TASK-02", "propose_rtl_links", "IP-FIFO", "snap", "2lane.v1",
                                     (part("AST-N2", 1),)).profile_id, "2lane.v1")

    def test_source_slicing_is_bounded_hash_addressed_and_utf8_safe(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            content = ("module α;\n" + "assign x = 1;\n" * 5000 + "endmodule\n").encode()
            path.write_bytes(content)
            source = open_source(path)
            refs = source_context_slices("ART-RTL", source, max_slice_bytes=1024)
            self.assertTrue(refs.complete)
            self.assertEqual(refs.source_bytes, refs.covered_bytes)
            self.assertGreater(len(refs), 1)
            self.assertTrue(all(ref.size_bytes <= 1024 for ref in refs))
            rebuilt = []
            with path.open("rb") as stream:
                for ref in refs:
                    stream.seek(ref.start_byte)
                    payload = stream.read(ref.size_bytes)
                    payload.decode("utf8")
                    self.assertEqual(sha256(payload).hexdigest(), ref.digest)
                    rebuilt.append(payload)
            self.assertEqual(b"".join(rebuilt), content)
            partial = source_context_slices("ART-RTL", source, max_slice_bytes=1024,
                                           max_total_bytes=1500)
            self.assertFalse(partial.complete)
            self.assertLess(partial.covered_bytes, partial.source_bytes)
            unicode_path = Path(folder) / "unicode.sv"
            unicode_path.write_bytes("αβγ".encode("utf8"))
            unicode_source = open_source(unicode_path)
            tiny_partial = source_context_slices("ART-RTL", unicode_source, max_slice_bytes=8,
                                                 max_total_bytes=1)
            self.assertFalse(tiny_partial.complete)
            self.assertEqual(tiny_partial.covered_bytes, 0)
            with self.assertRaisesRegex(ValueError, "unable to advance source slice"):
                source_context_slices("ART-RTL", unicode_source, max_slice_bytes=1,
                                      max_total_bytes=6)

    def test_rtl_slicing_preserves_modules_that_fit_provider_window(self):
        class FakeIndex:
            parseLevel = "L1"
            nodes = []

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "two_modules.sv"
            content = b"//pre\nmodule a; endmodule\n//mid\nmodule b; endmodule\n"
            path.write_bytes(content)
            source = open_source(path)
            index = FakeIndex()
            first = content.index(b"module a")
            first_end = content.index(b"endmodule", first) + len(b"endmodule")
            second = content.index(b"module b")
            second_end = content.index(b"endmodule", second) + len(b"endmodule")
            index.nodes = [
                {"locator": {"nodeKind": "ModuleDeclaration"}, "startByte": first, "endByte": first_end},
                {"locator": {"nodeKind": "ModuleDeclaration"}, "startByte": second, "endByte": second_end},
            ]
            result = rtl_context_slices("ART-RTL", source, index, max_slice_bytes=32)
            self.assertTrue(result.complete)
            self.assertEqual(result.strategy, "ast_module_hybrid")
            spans = {(item.start_byte, item.end_byte) for item in result.slices}
            self.assertIn((first, first_end), spans)
            self.assertIn((second, second_end), spans)
            self.assertEqual(b"".join(path.read_bytes()[s.start_byte:s.end_byte]
                                      for s in result.slices), content)

    def test_nested_ast_module_spans_choose_outer_range(self):
        class FakeIndex:
            parseLevel = "L1"
            nodes = [
                {"locator": {"nodeKind": "ModuleDeclaration"}, "startByte": 0, "endByte": 44},
                {"locator": {"nodeKind": "ModuleDeclaration"}, "startByte": 12, "endByte": 34},
            ]

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "nested.sv"
            content = b"module outer; module inner; endmodule endmodule\n"
            path.write_bytes(content)
            source = open_source(path)
            result = rtl_context_slices("ART-RTL", source, FakeIndex(), max_slice_bytes=128)
            self.assertEqual(result.strategy, "ast_module_hybrid")
            self.assertTrue(result.complete)

    def test_prepare_rtl_task_binds_ranges_to_loaded_core_snapshot(self):
        class FakeIndex:
            parseLevel = "L1"
            nodes = []

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fifo.sv"
            content = b"module fifo; endmodule\n"
            path.write_bytes(content)
            source = open_source(path)
            start = content.index(b"module")
            end = content.index(b"endmodule") + len(b"endmodule")
            ast_index = FakeIndex()
            ast_index.nodes = [{"locator": {"nodeKind": "ModuleDeclaration"},
                                "startByte": start, "endByte": end}]
            model = SimpleNamespace(
                records={
                    "ART-RTL": {"id": "ART-RTL", "kind": "Artifact", "artifactKind": "rtl"},
                    "REQ-FIFO-1": {"id": "REQ-FIFO-1", "kind": "Requirement",
                                   "title": "No write while full", "statement": "full blocks write",
                                   "applicability": {"profiles": ["default"], "condition": "full"},
                                   "acceptance": [{"id": "AC-1", "expected": "wr_accept=0"}],
                                   "sourceAnchors": []},
                },
                sources={"ART-RTL": source}, sv_indexes={"ART-RTL": ast_index},
                config={"projectId": "DEMO-FIFO"}, snapshot_id="snap-001", profile="default")
            spec_path = Path(folder) / "spec.md"
            spec_path.write_text("first\nsecond\n", encoding="utf8")
            model.sources["ART-SPEC"] = open_source(spec_path)
            model.records["REQ-FIFO-1"]["sourceAnchors"] = ["ANC-1", "ANC-2"]
            model.resolved = {"ANC-1", "ANC-2"}
            model.anchor_spans = {}
            for i in (1, 2):
                anchor = f"ANC-{i}"
                model.records[anchor] = {"kind": "Anchor", "artifact": "ART-SPEC"}
                model.anchor_spans[anchor] = dict(startLine=i, startColumn=1, endLine=i, endColumn=4)
            model.records["REQ-FIFO-2"] = dict(model.records["REQ-FIFO-1"], id="REQ-FIFO-2")
            with patch("task_router._span_excerpt", wraps=_span_excerpt) as excerpts:
                request, context = prepare_rtl_task(model, "ART-RTL", "TASK-RTL-1", ["REQ-FIFO-1", "REQ-FIFO-2"],
                                                    max_slice_bytes=32)
            self.assertEqual(excerpts.call_count, 2)
            self.assertIs(excerpts.call_args_list[0].args[0], excerpts.call_args_list[1].args[0])
            requirements = json.loads(request.preamble)["requirements"]
            self.assertEqual(len(requirements), 2)
            self.assertEqual(requirements[0]["sourceAnchors"], requirements[1]["sourceAnchors"])
            self.assertIn(b"fir", request.preamble)
            self.assertIn(b"sec", request.preamble)
            self.assertEqual(request.project_id, "DEMO-FIFO")
            self.assertEqual(request.snapshot_id, "snap-001")
            self.assertEqual(request.profile_id, "default")
            self.assertIn(b"full blocks write", request.preamble)
            self.assertEqual(request.slices, context.slices)
            provider = ProviderSpec("LOCAL-MODEL", "Local", frozenset({"propose_rtl_links"}),
                                    4096, frozenset({"internal"}), is_local=True)
            plan = self.router.plan(request, [provider])
            self.assertEqual(plan.status, "queued")
            self.assertEqual(plan.snapshot_id, model.snapshot_id)

    def test_loaded_fifo_uses_real_pyslang_ast_and_core_snapshot(self):
        model = load(ROOT / "examples" / "sync_fifo")
        artifact_id = next(record["id"] for record in model.by_kind["Artifact"]
                           if record.get("artifactKind") == "rtl")
        request, context = prepare_rtl_task(model, artifact_id, "TASK-RTL-FIFO", ["REQ-FIFO-003-A"])
        index = model.sv_index(artifact_id)
        self.assertTrue(index.parseLevel.startswith("L1"), index.diagnostics)
        self.assertEqual(context.strategy, "ast_module_hybrid")
        self.assertTrue(context.complete)
        self.assertEqual(context.source_bytes, context.covered_bytes)
        self.assertIn(b"pre[n]", request.preamble)
        provider = ProviderSpec("LOCAL-MODEL", "Local", frozenset({"propose_rtl_links"}),
                                1024 * 1024, frozenset({"internal"}), is_local=True)
        plan = self.router.plan(request, [provider])
        self.assertEqual(plan.status, "queued")
        self.assertEqual(plan.snapshot_id, model.snapshot_id)

    def test_model_response_becomes_validated_draft_trace_only(self):
        model = load(ROOT / "examples" / "sync_fifo")
        artifact_id = next(record["id"] for record in model.by_kind["Artifact"]
                           if record.get("artifactKind") == "rtl")
        requirement_id = "REQ-FIFO-003-A"
        task_request, _ = prepare_rtl_task(model, artifact_id, "TASK-RTL-RESPONSE", [requirement_id])
        provider = ProviderSpec("LOCAL-MODEL", "Local", frozenset({"propose_rtl_links"}),
                                2 * 1024 * 1024, frozenset({"internal"}), is_local=True)
        plan = self.router.plan(task_request, [provider])
        assignment = plan.assignments[0]
        source = model.sources[artifact_id]
        node = next(item for item in model.sv_index(artifact_id).nodes
                    if item["locator"]["nodeKind"] == "ModuleDeclaration")
        ref = next(item for item in assignment.slices
                   if item.start_byte <= node["startByte"] and item.end_byte >= node["endByte"])
        def read_range(item):
            with source.path.open("rb") as stream:
                source.check(stream)
                stream.seek(item.start_byte)
                return stream.read(item.size_bytes)
        materialized = self.router.materialize(task_request, plan, assignment, read_range)
        requirement = model.records[requirement_id]
        acceptance = requirement["acceptance"][0]["id"]
        proposal = {"requirementId": requirement_id, "acceptanceId": acceptance,
                    "relation": "implemented_by", "targetArtifactId": artifact_id,
                    "rangeId": ref.range_id, "span": node["span"], "role": "module",
                    "rationale": "Candidate span comes from the searched module context.",
                    "limitations": ["The module requires signal level review."],
                    "confidence": "candidate"}
        response = {"taskId": task_request.task_id, "snapshotId": model.snapshot_id,
                    "profileId": model.profile, "templateVersion": "test-v1",
                    "generatedAt": "2026-12-16T09:00:00+09:00", "proposals": [proposal],
                    "unresolved": [], "searchedArtifactIds": [artifact_id]}
        class FakeAdapter:
            ai_policy = approved_test_policy()
            provider_id = assignment.provider_id
            model_id = assignment.model_id
            is_local = assignment.is_local

            def generate(self, task, envelope):
                self.received = envelope
                return response

        adapter = FakeAdapter()
        from threading import Event
        from source_index import IndexCancelled
        cancelled = Event()
        def cancel_during_read(item):
            data = read_range(item)
            cancelled.set()
            return data
        with self.assertRaises(IndexCancelled):
            execute_assignment(model, task_request, plan, assignment, cancel_during_read,
                               adapter, cancelled=cancelled.is_set)
        self.assertFalse(hasattr(adapter, "received"))
        result = execute_assignment(model, task_request, plan, assignment, read_range, adapter)
        self.assertEqual(adapter.received.input_digest, assignment.input_digest)
        self.assertEqual(adapter.received.contexts, materialized.contexts)
        self.assertEqual(result["status"], "proposed")
        self.assertEqual(len(result["proposals"]), 1)
        candidate = result["proposals"][0]
        self.assertEqual(candidate["lifecycle"], "draft")
        self.assertEqual(candidate["origin"], "ai")
        self.assertEqual(len(candidate["extensions"]["newAnchors"]), 1)
        before_spans = dict(model.anchor_spans)
        import reviews
        checked, prepared_anchors = reviews._proposal(model, candidate)
        self.assertEqual(model.anchor_spans, before_spans)
        self.assertEqual(prepared_anchors[0]["snapshot"]["span"], node["span"])
        stale = dict(response, snapshotId="old-snapshot")
        with self.assertRaises(ValueError):
            validate_rtl_response(model, task_request, plan, assignment, materialized, stale)
        outside = dict(response, proposals=[dict(proposal, rangeId="RTL-NOT-ASSIGNED")])
        with self.assertRaises(ValueError):
            validate_rtl_response(model, task_request, plan, assignment, materialized, outside)
        tampered = replace(materialized, contexts=tuple((ref, b"x")
                                                       for ref, _ in materialized.contexts))
        with self.assertRaises(ValueError):
            validate_rtl_response(model, task_request, plan, assignment, tampered, response)
        class MismatchedAdapter(FakeAdapter):
            provider_id = "OTHER-MODEL"
        with self.assertRaisesRegex(ValueError, "does not match"):
            execute_assignment(model, task_request, plan, assignment, read_range, MismatchedAdapter())
        bad_acceptance = dict(response, proposals=[dict(proposal, acceptanceId="AC-NOT-REAL")])
        with self.assertRaises(ValueError):
            validate_rtl_response(model, task_request, plan, assignment, materialized, bad_acceptance)
        malformed = dict(response, proposals=[dict(proposal, targetArtifactId=[])])
        with self.assertRaises(ValueError):
            validate_rtl_response(model, task_request, plan, assignment, materialized, malformed)

    def test_duplicate_text_outside_assigned_bytes_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "same_line.sv"
            content = b"assign a=0; assign b=0;\n"
            path.write_bytes(content)
            source = open_source(path)
            context = source_context_slices("ART-RTL", source, max_slice_bytes=8, range_prefix="RTL")
            preamble = (b'{"contextVersion":1,"projectId":"DEMO-FIFO","snapshotId":"snap-1",'
                        b'"profileId":"default","requirements":[{"requirementId":"REQ-1",'
                        b'"acceptance":[{"id":"AC-1"}]}]}')
            request = TaskRequest("TASK-RANGE", "propose_rtl_links", "DEMO-FIFO", "snap-1", "default",
                                  context.slices, preamble=preamble)
            provider = ProviderSpec("LOCAL-MODEL", "Local", frozenset({"propose_rtl_links"}),
                                    1024, frozenset({"internal"}), is_local=True)
            router = TaskRouter(envelope_reserve=0)
            plan = router.plan(request, [provider])
            assignment = plan.assignments[0]
            with path.open("rb") as stream:
                materialized = router.materialize(request, plan, assignment,
                    lambda ref: (stream.seek(ref.start_byte), stream.read(ref.size_bytes))[1])
            model = SimpleNamespace(config={"projectId": "DEMO-FIFO"}, snapshot_id="snap-1",
                                    profile="default", sources={"ART-RTL": source},
                                    records={"ART-RTL": {"kind": "Artifact", "artifactKind": "rtl"}},
                                    by_kind={}, anchor_spans={}, resolved=set())
            outside = next(ref for ref in assignment.slices if ref.start_byte == 0)
            second_start = content.index(b"assign", content.index(b"assign") + 1)
            response = {"taskId": request.task_id, "snapshotId": request.snapshot_id,
                        "profileId": request.profile_id, "templateVersion": "test-v1",
                        "generatedAt": "2026-12-16T09:00:00+09:00", "unresolved": [],
                        "searchedArtifactIds": ["ART-RTL"], "proposals": [{
                            "requirementId": "REQ-1", "acceptanceId": "AC-1",
                            "relation": "implemented_by", "targetArtifactId": "ART-RTL",
                            "rangeId": outside.range_id,
                            "span": {"startLine": 1, "startColumn": second_start + 1,
                                     "endLine": 1, "endColumn": second_start + 7},
                            "role": "implementation", "rationale": "same-line repeated text",
                            "limitations": [], "confidence": "candidate"}]}
            with self.assertRaisesRegex(ValueError, "byte span"):
                validate_rtl_response(model, request, plan, assignment, materialized, response)

    def test_materialize_verifies_digest_and_explicit_remote_permission(self):
        payload = b"bounded RTL range"
        ref = ContextSlice("ART-RTL", "AST-N1", 0, len(payload), sha256(payload).hexdigest())
        request = task("propose_rtl_links", [ref], allowed=True)
        # Explicit per-task permission is necessary for a remote assignment.
        request = TaskRequest(request.task_id, request.kind, request.project_id, request.snapshot_id,
                              request.profile_id, request.slices, request.sensitivity, True,
                              b"requirement context")
        router = TaskRouter(envelope_reserve=0)
        provider = ProviderSpec("MODEL-B", "Model-B", frozenset({"propose_rtl_links"}), 1024,
                                frozenset({"internal"}))
        plan = router.plan(request, [provider], external_send_enabled=True)
        assignment = plan.assignments[0]
        with self.assertRaises(PermissionError):
            router.materialize(request, plan, assignment, lambda _: payload)
        envelope = router.materialize(request, plan, assignment, lambda _: payload,
                                      external_send_enabled=True)
        self.assertEqual(envelope.contexts[0][1], payload)
        self.assertEqual(envelope.preamble, b"requirement context")
        self.assertEqual(assignment.context_bytes, len(payload) + len(envelope.preamble))
        with self.assertRaises(ValueError):
            router.materialize(request, plan, assignment, lambda _: b"tampered",
                                external_send_enabled=True)
        changed = TaskRequest(request.task_id, request.kind, request.project_id, request.snapshot_id,
                              request.profile_id, request.slices, request.sensitivity, True, b"changed")
        with self.assertRaises(ValueError):
            router.materialize(changed, plan, assignment, lambda _: payload,
                               external_send_enabled=True)
        changed_slices = TaskRequest(request.task_id, request.kind, request.project_id, request.snapshot_id,
                                    request.profile_id,
                                    (ContextSlice("ART-RTL", "AST-N2", 0, len(payload),
                                                  sha256(payload).hexdigest()),),
                                    request.sensitivity, True, request.preamble)
        with self.assertRaises(ValueError):
            router.materialize(changed_slices, plan, assignment, lambda _: payload,
                               external_send_enabled=True)
        changed_policy = TaskRequest(request.task_id, request.kind, request.project_id, request.snapshot_id,
                                    request.profile_id, request.slices, "restricted", True,
                                    request.preamble)
        with self.assertRaises(ValueError):
            router.materialize(changed_policy, plan, assignment, lambda _: payload,
                               external_send_enabled=True)

    def test_pattern_task_returns_schema_checked_draft_candidate(self):
        model = load(ROOT / "examples" / "sync_fifo")
        requirement_id = "REQ-FIFO-001"
        obligation = next(item for item in model.by_kind["VerificationObligation"]
                          if item["requirementId"] == requirement_id
                          and item["profileId"] == model.profile
                          and item["applicability"] == "applicable")
        request, ranges = prepare_pattern_task(model, "TASK-PATTERN-001", [requirement_id])
        import json
        for ref in request.slices:
            payload = ranges[ref.range_id]
            metadata = dict(artifactId=ref.artifact_id, rangeId=ref.range_id,
                            startByte=ref.start_byte, endByte=ref.end_byte,
                            startLine=ref.start_line, endLine=ref.end_line,
                            digest=ref.digest, text=payload.decode('utf8'))
            self.assertEqual(ref.planning_bytes, len(json.dumps(metadata, ensure_ascii=False).encode('utf8')) + 1)
        provider = ProviderSpec("MODEL-B", "Local-Pattern", frozenset({"propose_pattern"}),
                                600_000, frozenset({"internal"}), is_local=True)
        plan = TaskRouter().plan(request, [provider])
        assignment = plan.assignments[0]
        candidate = {"title": "Sequence and response order", "description": "Exercise accepted data order.",
                     "requirements": [requirement_id], "viewpoints": [obligation["viewpoint"]],
                     "method": "simulation", "preconditions": [],
                     "stimulus": [{"id": "ST-AI-01", "event": "posedge clk", "repeat": 1,
                                   "action": "Write a distinct value, then read it."}],
                     "expected": [{"id": "CP-AI-01", "stimulusRef": "ST-AI-01",
                                   "timing": "After accepted read", "expected": "The accepted value is returned.",
                                   "observables": ["rd_data", "rd_valid"],
                                   "obligationRefs": [obligation["id"]]}]}
        response = {"taskId": request.task_id, "snapshotId": model.snapshot_id,
                    "profileId": model.profile, "templateVersion": "test-pattern-v1",
                    "generatedAt": "2026-12-16T09:00:00+09:00", "candidates": [candidate],
                    "unresolved": []}

        class FakeAdapter:
            ai_policy = approved_test_policy()
            provider_id = assignment.provider_id
            model_id = assignment.model_id
            is_local = assignment.is_local
            def generate(self, task, materialized):
                self.materialized = materialized
                return response

        adapter = FakeAdapter()
        result = execute_pattern_assignment(model, request, plan, assignment,
                                            lambda ref: ranges[ref.range_id], adapter)
        self.assertEqual(result["status"], "proposed")
        self.assertEqual(len(result["proposals"]), 1)
        self.assertEqual(result["proposals"][0]["lifecycle"], "draft")
        self.assertEqual(result["proposals"][0]["extensions"]["aiProposal"]["status"], "candidate")
        tampered = dict(response, candidates=[dict(candidate, requirements=["REQ-NOT-ASSIGNED"])])
        adapter.generate = lambda task, materialized: tampered
        with self.assertRaisesRegex(ValueError, "scope"):
            execute_pattern_assignment(model, request, plan, assignment,
                                       lambda ref: ranges[ref.range_id], adapter)

    def test_checkpoint_link_uses_exact_quote_and_pattern_field(self):
        model = load(ROOT / "examples" / "sync_fifo")
        pattern_id, artifact_id = "VP-FIFO-001-01", "ART-SVA"
        request, context = prepare_checkpoint_link_task(model, pattern_id, artifact_id, "TASK-CHK-001")
        provider = ProviderSpec("MODEL-B", "Local-Checkpoint", frozenset({"propose_checkpoint_links"}),
                                600_000, frozenset({"internal"}), is_local=True)
        plan = TaskRouter().plan(request, [provider]); assignment = plan.assignments[0]
        ref = next(ref for ref in assignment.slices
                   if ref.start_line <= 1 <= ref.end_line)
        source = model.sources[artifact_id]
        line = next(line for line in range(ref.start_line, ref.end_line + 1)
                    if source.read(line, 1)[0].strip())
        span = {"startLine": line, "startColumn": 1,
                "endLine": line, "endColumn": len(source.read(line, 1)[0]) + 1}
        quote = source.read(span["startLine"], 1)[0]
        response = {"taskId": request.task_id, "snapshotId": model.snapshot_id,
            "profileId": model.profile, "templateVersion": "test-checkpoint-v1",
            "generatedAt": "2026-12-16T10:00:00Z", "unresolved": [],
            "proposals": [{"checkpointId": "CP-01", "relation": "observed_by",
                "targetArtifactId": artifact_id, "rangeId": ref.range_id, "span": span,
                "quote": quote, "role": "assertion", "rationale": "Assertion observes FIFO order.",
                "limitations": ["No formal run performed."]}]}
        class FakeAdapter:
            ai_policy = approved_test_policy()
            provider_id = assignment.provider_id; model_id = assignment.model_id; is_local = assignment.is_local
            def generate(self, task, materialized): return response
        def read_range(item):
            with source.path.open("rb") as stream:
                stream.seek(item.start_byte); return stream.read(item.size_bytes)
        result = execute_checkpoint_link_assignment(model, request, plan, assignment, read_range, FakeAdapter())
        trace = result["proposals"][0]
        self.assertEqual(trace["from"], {"id": pattern_id, "fieldId": "CP-01"})
        self.assertEqual(trace["relation"], "observed_by")
        self.assertEqual(trace["lifecycle"], "draft")
        forged = dict(response, proposals=[dict(response["proposals"][0], quote="fabricated")])
        class ForgedAdapter(FakeAdapter):
            def generate(self, task, materialized): return forged
        with self.assertRaisesRegex(ValueError, "quote does not match"):
            execute_checkpoint_link_assignment(model, request, plan, assignment, read_range, ForgedAdapter())

    def test_large_checkpoint_artifact_is_routed_to_astra_without_widening_payload(self):
        payload=b"bounded source excerpt"
        ref=ContextSlice("ART-SVA","CHK-00000000",0,len(payload),sha256(payload).hexdigest(),1,1)
        request=TaskRequest("TASK-LARGE-CHK","propose_checkpoint_links","IP-FIFO","b"*64,"default",
            (ref,),external_allowed=True,preamble=b'{"sourceBytes":2000000}')
        providers=[ProviderSpec("MODEL-B","small",frozenset({"propose_checkpoint_links"}),600_000,
                    frozenset({"internal"}),is_local=True),
                   ProviderSpec("ASTRA","large",frozenset({"propose_checkpoint_links"}),4_000_000,
                    frozenset({"internal"}),is_local=False,priority=100)]
        plan=TaskRouter().plan(request,providers,external_send_enabled=True)
        self.assertEqual([item.provider_id for item in plan.assignments],["ASTRA"])
        self.assertEqual(plan.assignments[0].context_bytes,len(request.preamble)+len(payload))

    def test_small_checkpoint_prefers_capable_general_provider(self):
        payload=b"bounded source excerpt"
        ref=ContextSlice("ART-SVA","CHK-00000000",0,len(payload),sha256(payload).hexdigest(),1,1)
        request=TaskRequest("TASK-CHK-SMALL","propose_checkpoint_links","IP-FIFO","b"*64,"default",
            (ref,),external_allowed=True,preamble=b'{"sourceBytes":400000}')
        providers=[ProviderSpec("MODEL-B","small",frozenset({"propose_checkpoint_links"}),600_000,
                    frozenset({"internal"}),is_local=True),
                   ProviderSpec("ASTRA","large",frozenset({"propose_checkpoint_links"}),4_000_000,
                    frozenset({"internal"}),is_local=False,priority=100)]
        plan=TaskRouter().plan(request,providers,external_send_enabled=True)
        self.assertEqual([item.provider_id for item in plan.assignments],["MODEL-B"])

    def test_small_change_impact_prefers_capable_general_provider(self):
        payload=b"small current excerpt"
        ref=ContextSlice("ART-RTL","CHG00-00000000",0,len(payload),sha256(payload).hexdigest(),1,1)
        request=TaskRequest("TASK-IMPACT-SMALL","review_change_impact","IP-FIFO","b"*64,"default",
            (ref,),external_allowed=True,preamble=b'{"changedSourceBytes":[400000]}')
        providers=[ProviderSpec("MODEL-B","small",frozenset({"review_change_impact"}),600_000,
                    frozenset({"internal"}),is_local=True),
                   ProviderSpec("ASTRA","large",frozenset({"review_change_impact"}),4_000_000,
                    frozenset({"internal"}),is_local=False,priority=100)]
        plan=TaskRouter().plan(request,providers,external_send_enabled=True)
        self.assertEqual([item.provider_id for item in plan.assignments],["MODEL-B"])

    def test_large_change_impact_uses_astra_while_context_stays_bounded(self):
        payload=b"small current excerpt"
        ref=ContextSlice("ART-RTL","CHG00-00000000",0,len(payload),sha256(payload).hexdigest(),1,1)
        request=TaskRequest("TASK-LARGE-IMPACT","review_change_impact","IP-FIFO","b"*64,"default",
            (ref,),external_allowed=True,preamble=b'{"changedSourceBytes":[5000000]}')
        providers=[ProviderSpec("MODEL-B","small",frozenset({"review_change_impact"}),600_000,
                    frozenset({"internal"}),is_local=True),
                   ProviderSpec("ASTRA","large",frozenset({"review_change_impact"}),4_000_000,
                    frozenset({"internal"}),priority=100)]
        plan=TaskRouter().plan(request,providers,external_send_enabled=True)
        self.assertEqual([item.provider_id for item in plan.assignments],["ASTRA"])
        self.assertEqual(plan.assignments[0].context_bytes,len(request.preamble)+len(payload))

    def test_large_source_sampling_spreads_windows_and_keeps_line_coordinates(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"wide.sv"
            path.write_text("".join("signal_%05d <= data;\n"%i for i in range(100000)),encoding="utf8")
            source=open_source(path)
            sampled=sampled_source_context_slices("ART-SVA",source,max_slice_bytes=4096,
                max_total_bytes=8192,range_prefix="CHK")
            self.assertEqual(sampled.strategy,"sparse_even_sample")
            self.assertFalse(sampled.complete)
            self.assertEqual(len(sampled.slices),2)
            self.assertGreater(sampled.slices[1].start_line,50000)
            self.assertLessEqual(sampled.covered_bytes,8192)


if __name__ == "__main__":
    unittest.main()
