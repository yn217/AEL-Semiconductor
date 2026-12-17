from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Event
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from serve import bounded_assignments, ordered_assignment_batches


class OrderedAssignmentTests(unittest.TestCase):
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
