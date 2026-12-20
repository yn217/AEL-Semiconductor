import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from serve import State
from source_index import IndexCancelled
from task_router import ProviderSpec


class ProviderLoadTest(unittest.TestCase):
    def test_local_wait_is_counted_and_cancelable(self):
        state = State.__new__(State)
        state.task_providers = (ProviderSpec("LOCAL", "Local", frozenset(), 100,
                                            frozenset({"internal"}), is_local=True),)
        state.task_adapters = {}
        state.local_adapter_locks = {"LOCAL": threading.Lock()}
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
