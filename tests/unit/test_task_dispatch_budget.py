from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from threading import Event
import unittest
from unittest.mock import Mock

from task_dispatch_budget import TaskDispatchBudget


class TaskDispatchBudgetTests(unittest.TestCase):
    def test_output_reservations_and_unknown_history(self):
        from task_dispatch_budget import TaskBudgetExhausted
        task = SimpleNamespace(task_id="TASK-1", snapshot_id="SNAP-1", profile_id="default")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "budget.sqlite"
            budget = TaskDispatchBudget(path, None, 100)
            budget.reserve(task, 2, 60)
            with self.assertRaises(TaskBudgetExhausted):
                budget.reserve(task, 1, 50)
            self.assertEqual(budget.status(task)["reserved"], 2)
            self.assertEqual(budget.status(task)["outputTokens"]["remaining"], 40)
            with self.assertRaises(TaskBudgetExhausted):
                TaskDispatchBudget(path, None, 30).reserve(task, 1, 1)
            with self.assertRaises(TaskBudgetExhausted):
                TaskDispatchBudget(path, None, 200).reserve(task, 1, 1)
            other = SimpleNamespace(task_id="TASK-2", snapshot_id="SNAP-1", profile_id="default")
            TaskDispatchBudget(path, None).reserve(other)
            with self.assertRaises(TaskBudgetExhausted):
                budget.reserve(other, 1, 1)

    def test_schedulers_drain_started_work_without_submitting_entire_plan(self):
        from serve import bounded_assignments, provider_ordered_batches, stop_on_task_budget
        from task_dispatch_budget import TaskBudgetExhausted
        assignments = [SimpleNamespace(provider_id="ASTRA") for _ in range(100)]
        for ordered in (False, True):
            stopped, calls = Event(), []
            def execute(assignment):
                calls.append(assignment)
                raise TaskBudgetExhausted()
            guarded = stop_on_task_budget(execute, stopped)
            with ThreadPoolExecutor(max_workers=1) as pool:
                if ordered:
                    futures = [future for _, batch in provider_ordered_batches(
                        pool, guarded, assignments, {"ASTRA": 1}, 1, stop_requested=stopped.is_set)
                               for _, future in batch]
                else:
                    futures = [future for _, future in bounded_assignments(
                        pool, guarded, assignments, limit=1, stop_requested=stopped.is_set)]
            self.assertTrue(stopped.is_set())
            self.assertEqual(len(futures), len(calls))
            self.assertLessEqual(len(calls), 2)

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
            self.assertEqual(restarted.status(task), dict(reserved=2, limit=3, remaining=1))
            restarted.reserve(task)
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                restarted.reserve(task)
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                TaskDispatchBudget(path, None).reserve(task)
            self.assertEqual(restarted.status(task)["remaining"], 0)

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
