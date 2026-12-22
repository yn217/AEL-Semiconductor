from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from task_dispatch_budget import TaskDispatchBudget


class TaskDispatchBudgetTests(unittest.TestCase):
    def test_guard_reserves_retry_capacity_before_dispatch(self):
        from serve import SnapshotTaskAdapter
        task = SimpleNamespace(task_id="TASK-1", snapshot_id="SNAP-1", profile_id="default")
        adapter = SimpleNamespace(max_retries=1, generate=Mock(return_value="candidate"))
        with TemporaryDirectory() as directory:
            budget = TaskDispatchBudget(Path(directory) / "budget.sqlite", 3)
            guard = SnapshotTaskAdapter(adapter, lambda: None, budget)
            self.assertEqual(guard.generate(task, "assignment"), "candidate")
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                guard.generate(task, "assignment")
            adapter.generate.assert_called_once()

    def test_reservations_survive_restart_and_cannot_raise_limit(self):
        task = SimpleNamespace(task_id="TASK-1", snapshot_id="SNAP-1", profile_id="default")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "budget.sqlite"
            TaskDispatchBudget(path, 3).reserve(task, 2)
            restarted = TaskDispatchBudget(path, 100)
            restarted.reserve(task)
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                restarted.reserve(task)
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                TaskDispatchBudget(path, None).reserve(task)

    def test_parallel_reservations_do_not_exceed_limit(self):
        task = SimpleNamespace(task_id="TASK-1", snapshot_id="SNAP-1", profile_id="default")
        with TemporaryDirectory() as directory:
            budget = TaskDispatchBudget(Path(directory) / "budget.sqlite", 5)
            def reserve(_):
                try:
                    budget.reserve(task)
                    return True
                except RuntimeError:
                    return False
            with ThreadPoolExecutor(max_workers=8) as executor:
                self.assertEqual(sum(executor.map(reserve, range(24))), 5)

    def test_unlimited_usage_is_counted_before_limit_is_set(self):
        task = SimpleNamespace(task_id="TASK-1", snapshot_id="SNAP-1", profile_id="default")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "budget.sqlite"
            TaskDispatchBudget(path, None).reserve(task, 4)
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                TaskDispatchBudget(path, 4).reserve(task)
