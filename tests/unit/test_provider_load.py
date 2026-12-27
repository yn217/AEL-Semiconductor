import sys
import threading
import unittest
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import State, ordered_assignment_batches
from source_index import IndexCancelled
from task_router import ProviderSpec
from providers import load_provider_config


class ProviderLoadTest(unittest.TestCase):
    def test_job_parallelism_uses_only_planned_provider_capacity(self):
        state = State.__new__(State)
        state.task_providers = (
            ProviderSpec('ASTRA', 'Astra', frozenset(), 100, frozenset(), max_concurrent_requests=8),
            ProviderSpec('SOL', 'Sol', frozenset(), 100, frozenset(), max_concurrent_requests=8),
            ProviderSpec('LOCAL', 'Local', frozenset(), 100, frozenset(), is_local=True,
                         max_concurrent_requests=8),
            ProviderSpec('OTHER', 'Other', frozenset(), 100, frozenset(), max_concurrent_requests=8))
        def plan(*ids):
            return SimpleNamespace(assignments=[SimpleNamespace(provider_id=p) for p in ids])
        self.assertEqual(state.provider_parallelism(plan('ASTRA', 'ASTRA')), 8)
        self.assertEqual(state.provider_parallelism(plan('ASTRA', 'SOL', 'LOCAL')), 16)
        self.assertEqual(state.provider_parallelism(plan('LOCAL')), 1)
        self.assertEqual(state.provider_parallelism(plan()), 1)

    def test_ordered_scheduler_uses_configured_parallelism(self):
        barrier = threading.Barrier(4, timeout=5)
        def execute(index):
            barrier.wait()
            return index
        with ThreadPoolExecutor(max_workers=4) as pool:
            values = [future.result() for _, batch in ordered_assignment_batches(
                pool, execute, range(4), limit=4) for _, future in batch]
        self.assertEqual(values, list(range(4)))

    def test_provider_concurrency_configuration(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "providers.json"
            entry = dict(providerId="ASTRA", modelId="Astra", baseUrl="https://example.com/v1",
                         apiKeyEnv="UNUSED_TEST_PROVIDER_KEY")
            for value in (None, 1, 4, 8, 0, 9, True, "4"):
                with self.subTest(value=value):
                    configured = dict(entry)
                    if value is not None:
                        configured["maxConcurrentRequests"] = value
                    path.write_text(json.dumps({"providers": [configured]}), encoding="utf-8")
                    if value is None or type(value) is int and 1 <= value <= 8:
                        specs, _ = load_provider_config(path)
                        self.assertEqual(specs[0].max_concurrent_requests, value or 2)
                    else:
                        with self.assertRaises(ValueError):
                            load_provider_config(path)

    def test_remote_slots_are_shared_and_wait_is_cancelable(self):
        state = State.__new__(State)
        state.local_adapter_locks = {}
        state.provider_slots = {"ASTRA": threading.BoundedSemaphore(2),
                                "OTHER": threading.BoundedSemaphore(1)}
        state.provider_load_lock = threading.Lock()
        state.provider_load = {}
        cancel, stopped = threading.Event(), threading.Event()
        errors = []

        def wait_for_provider():
            try:
                with state.provider_execution("ASTRA", cancel.is_set):
                    errors.append("unexpected execution")
            except IndexCancelled:
                stopped.set()

        with state.provider_execution("ASTRA"), state.provider_execution("ASTRA"):
            worker = threading.Thread(target=wait_for_provider)
            worker.start()
            try:
                for _ in range(500):
                    with state.provider_load_lock:
                        if state.provider_load.get("ASTRA") == 3:
                            break
                    stopped.wait(.01)
                with state.provider_load_lock:
                    self.assertEqual(state.provider_load["ASTRA"], 3)
                with state.provider_execution("OTHER"):
                    self.assertFalse(stopped.is_set())
            finally:
                cancel.set()
                worker.join(5)
            self.assertTrue(stopped.is_set())
        self.assertFalse(errors)
        self.assertEqual(state.provider_load, {})

    def test_local_wait_is_counted_and_cancelable(self):
        state = State.__new__(State)
        state.task_providers = (ProviderSpec("LOCAL", "Local", frozenset(), 100,
                                            frozenset({"internal"}), is_local=True),)
        state.task_adapters = {}
        state.local_adapter_locks = {"LOCAL": threading.Lock()}
        state.provider_slots = {}
        state.provider_load_lock = threading.Lock()
        state.provider_load = {}
        cancel = threading.Event()
        stopped = threading.Event()
        errors = []

        def wait_for_provider():
            try:
                with state.provider_execution("LOCAL", cancel.is_set):
                    errors.append("unexpected execution")
            except IndexCancelled:
                stopped.set()

        with state.provider_execution("LOCAL"):
            worker = threading.Thread(target=wait_for_provider)
            worker.start()
            try:
                for _ in range(500):
                    if state.routing_providers()[0].in_flight == 2:
                        break
                    stopped.wait(.01)
                self.assertEqual(state.routing_providers()[0].in_flight, 2)
            finally:
                cancel.set()
                worker.join(5)
            self.assertTrue(stopped.is_set())
            self.assertEqual(state.routing_providers()[0].in_flight, 1)
        self.assertEqual(state.routing_providers()[0].in_flight, 0)
        self.assertFalse(errors)


if __name__ == "__main__":
    unittest.main()
