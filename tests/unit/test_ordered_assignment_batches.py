from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import IndexedAssignments, bounded_assignments, ordered_assignment_batches, provider_ordered_batches


class OrderedAssignmentTests(unittest.TestCase):
    def test_resumed_provider_view_preserves_original_positions(self):
        assignments = [SimpleNamespace(provider_id="ASTRA", index=i) for i in range(12)]
        assignments[10].provider_id = "SOL"
        remaining = [2, 4, 6, 8, 10, 11]
        other_started = Event()

        def execute(assignment):
            if assignment.provider_id == "SOL":
                other_started.set()
            elif assignment.index == 2 and not other_started.wait(3):
                raise TimeoutError("second provider was starved")
            return assignment.index

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [(remaining[index], future.result())
                       for _, batch in provider_ordered_batches(pool, execute,
                           IndexedAssignments(assignments, remaining), {"ASTRA": 1, "SOL": 1}, 2)
                       for index, future in batch]
        self.assertEqual(results, [(i, i) for i in remaining])

    def test_provider_queue_reaches_other_model_and_preserves_order(self):
        assignments = [SimpleNamespace(provider_id="ASTRA", index=i) for i in range(30)]
        assignments.append(SimpleNamespace(provider_id="SOL", index=30))
        other_started = Event()

        def execute(assignment):
            if assignment.provider_id == "SOL":
                other_started.set()
            elif assignment.index == 0 and not other_started.wait(3):
                raise TimeoutError("second provider was starved")
            return assignment.index

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [(index, future.result())
                       for _, batch in provider_ordered_batches(
                           pool, execute, assignments, {"ASTRA": 1, "SOL": 1}, 2)
                       for index, future in batch]
        self.assertEqual(results, [(i, i) for i in range(31)])

    def test_provider_queue_validates_capacity_and_empty_plan(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertEqual(list(provider_ordered_batches(pool, str, [], {}, 1)), [])
            with self.assertRaises(ValueError):
                list(provider_ordered_batches(pool, str, [], {"ASTRA": 0}, 1))

    def test_snapshot_change_stops_submitting_remaining_assignments(self):
        for ordered in (False, True):
            with self.subTest(ordered=ordered), ThreadPoolExecutor(max_workers=1) as pool:
                calls, submitted = [], []
                def execute(index):
                    calls.append(index)
                    return index
                def check():
                    submitted.append(True)
                    if len(submitted) > 1:
                        raise RuntimeError("snapshot changed")
                if ordered:
                    batches = ordered_assignment_batches(pool, execute, range(10000), 1, check)
                    self.assertEqual(next(batches)[0], 1)
                else:
                    batches = bounded_assignments(pool, execute, range(10000), 1, check)
                    self.assertEqual(next(batches)[0], 0)
                with self.assertRaisesRegex(RuntimeError, "snapshot changed"):
                    next(batches)
                self.assertEqual(calls, [0])

    def test_refills_before_slow_first_result_and_preserves_order(self):
        third_started = Event()

        def execute(index):
            if index == 0 and not third_started.wait(3):
                raise TimeoutError("idle worker was not refilled")
            if index == 2:
                third_started.set()
            return index

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [(index, future.result())
                       for _, batch in ordered_assignment_batches(pool, execute, range(5), 2)
                       for index, future in batch]
        self.assertEqual(results, [(i, i) for i in range(5)])

    def test_failed_future_is_preserved_in_order(self):
        def execute(index):
            if index == 1:
                raise ValueError("failed")
            return index

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [(index, future)
                       for _, batch in ordered_assignment_batches(pool, execute, range(3), 2)
                       for index, future in batch]
        self.assertEqual([index for index, _ in results], [0, 1, 2])
        with self.assertRaises(ValueError):
            results[1][1].result()

    def test_invalid_limit(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.assertRaises(ValueError):
                list(ordered_assignment_batches(pool, str, [], 0))

    def test_accepts_single_pass_iterators_with_bounded_lookahead(self):
        consumed = []
        def values():
            for index in range(1000):
                consumed.append(index)
                yield index

        with ThreadPoolExecutor(max_workers=2) as pool:
            batches = ordered_assignment_batches(pool, lambda value: value, values(), 2)
            _, first = next(batches)
            self.assertLessEqual(len(consumed), 4)
            results = [future.result() for _, future in first]
            results.extend(future.result() for _, batch in batches for _, future in batch)
        self.assertEqual(results, list(range(1000)))
