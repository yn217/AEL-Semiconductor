from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from providers import load_provider_config
from task_router import ContextSlice, TaskRequest, TaskRouter


EXAMPLE = ROOT / "provider-config.example.json"
CAPABILITIES = {
    "extract_requirement",
    "propose_checkpoint_links",
    "propose_pattern",
    "propose_rtl_links",
    "review_change_impact",
    "review_conflict",
}
ASTRA = ("ASTRA", "gpt-6.3-astra")
SOL = ("MODEL-B", "gpt-6.2-sol")


def source_size_preamble(kind, slices):
    total = sum(item.size_bytes for item in slices)
    if kind == "review_change_impact":
        return json.dumps({"changedSourceBytes": [total]}).encode("utf8")
    if kind == "propose_checkpoint_links":
        return json.dumps({"sourceBytes": total}).encode("utf8")
    return b""


class ProviderExampleTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {}, clear=True):
            self.specs, self.adapters = load_provider_config(EXAMPLE)
        self.router = TaskRouter()

    def test_example_declares_model_capabilities_and_requires_credentials(self):
        self.assertEqual(
            {(spec.provider_id, spec.model_id): spec.capabilities for spec in self.specs},
            {ASTRA: CAPABILITIES, SOL: CAPABILITIES},
        )
        self.assertEqual(self.adapters, {})

    def test_each_task_kind_routes_small_context_to_sol_and_large_context_to_astra(self):
        small = ContextSlice("ART-RTL", "RANGE-S", 0, 1024, "a" * 64)
        large = (
            ContextSlice("ART-RTL", "RANGE-A", 0, 600_000, "b" * 64),
            ContextSlice("ART-RTL", "RANGE-B", 600_000, 1_200_000, "c" * 64),
        )
        for kind in sorted(CAPABILITIES):
            for slices, expected_providers in (((small,), [SOL]), (large, [ASTRA, ASTRA])):
                with self.subTest(kind=kind, expected_providers=expected_providers):
                    task = TaskRequest("TASK-1", kind, "IP-FIFO", "snap", "default",
                                       slices, external_allowed=True,
                                       preamble=source_size_preamble(kind, slices))
                    plan = self.router.plan(task, self.specs, external_send_enabled=True)
                    self.assertEqual(plan.status, "queued")
                    self.assertEqual(plan.unprocessed, ())
                    self.assertEqual(
                        [(item.provider_id, item.model_id) for item in plan.assignments],
                        expected_providers,
                    )
                    self.assertEqual(tuple(ref for item in plan.assignments for ref in item.slices),
                                     slices)

    def test_large_task_without_source_size_metadata_is_not_routed(self):
        for kind in ("propose_checkpoint_links", "review_change_impact"):
            with self.subTest(kind=kind):
                large = (ContextSlice("ART-RTL", "RANGE-A", 0, 1_200_000, "b" * 64),)
                task = TaskRequest("TASK-1", kind, "IP-FIFO", "snap", "default",
                                   large, external_allowed=True)
                plan = self.router.plan(task, self.specs, external_send_enabled=True)
                self.assertEqual(plan.status, "incomplete_search")
                self.assertEqual(plan.assignments, ())

    def test_credentials_do_not_override_external_send_permissions(self):
        payload = b"rtl"
        source = ContextSlice("ART-RTL", "RANGE-1", 0, len(payload), sha256(payload).hexdigest())
        with patch.dict(os.environ, {"SAEL_OPENAI_API_KEY": "example-test-key"}, clear=True):
            specs, adapters = load_provider_config(EXAMPLE)
        self.assertEqual(set(adapters), {ASTRA[0], SOL[0]})
        permitted = TaskRequest("TASK-1", "propose_rtl_links", "IP-FIFO", "snap", "default",
                                (source,), external_allowed=True)
        denied = TaskRequest("TASK-2", "propose_rtl_links", "IP-FIFO", "snap", "default",
                             (source,))
        self.assertEqual(self.router.plan(permitted, specs).assignments, ())
        self.assertEqual(
            self.router.plan(denied, specs, external_send_enabled=True).assignments, (),
        )

        plan = self.router.plan(permitted, specs, external_send_enabled=True)
        read_range = Mock(return_value=payload)
        with self.assertRaisesRegex(PermissionError, "external context delivery is disabled"):
            self.router.materialize(permitted, plan, plan.assignments[0], read_range)
        read_range.assert_not_called()

    def test_example_with_an_unsupported_capability_is_rejected(self):
        config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        config["providers"][0]["capabilities"].append("unsupported_example_task")
        with TemporaryDirectory() as directory:
            path = Path(directory) / EXAMPLE.name
            path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid provider capability declaration"):
                load_provider_config(path)


if __name__ == "__main__":
    unittest.main()
