import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis_budget import AnalysisBudget
from source_index import IndexCancelled


class AnalysisBudgetTest(unittest.TestCase):
    def test_canceling_head_unblocks_smaller_request(self):
        budget = AnalysisBudget(10, 2)
        cancel, entered = Event(), Event()
        def wait(size, token=None):
            with budget.reserve(size, token):
                entered.set()
        def queued(count):
            with budget._condition:
                self.assertTrue(budget._condition.wait_for(lambda: len(budget._waiting) == count, 5))
        with budget.reserve(8), ThreadPoolExecutor(2) as pool:
            head = pool.submit(wait, 5, cancel)
            queued(1)
            tail = pool.submit(wait, 2)
            queued(2)
            cancel.set()
            with self.assertRaises(IndexCancelled):
                head.result(5)
            self.assertTrue(entered.wait(5))
            tail.result(5)
        self.assertEqual((budget._bytes, budget._jobs), (0, 0))

    def test_fifo_byte_and_job_limits_and_release(self):
        budget = AnalysisBudget(10, 2)
        first_in, first_out, second_in, second_out, third_in = (Event() for _ in range(5))
        order = []

        def run(size, entered, release=None):
            with budget.reserve(size):
                order.append(size)
                entered.set()
                if release:
                    self.assertTrue(release.wait(5))

        def queued(count):
            with budget._condition:
                self.assertTrue(budget._condition.wait_for(lambda: len(budget._waiting) == count, 5))

        with ThreadPoolExecutor(3) as pool:
            first = pool.submit(run, 8, first_in, first_out)
            self.assertTrue(first_in.wait(5))
            second = pool.submit(run, 5, second_in, second_out)
            queued(1)
            third = pool.submit(run, 2, third_in)
            try:
                queued(2)
                self.assertFalse(third_in.is_set())
                first_out.set()
                self.assertTrue(second_in.wait(5))
                self.assertTrue(third_in.wait(5))
            finally:
                first_out.set()
                second_out.set()
            for task in (first, second, third):
                task.result(5)
        self.assertEqual(order[0], 8)
        self.assertCountEqual(order[1:], [5, 2])
        self.assertEqual((budget._bytes, budget._jobs), (0, 0))

    def test_exception_releases_and_oversize_is_rejected(self):
        budget = AnalysisBudget(10, 1)
        with self.assertRaises(RuntimeError):
            with budget.reserve(10):
                raise RuntimeError()
        with budget.reserve(10):
            self.assertEqual(budget._jobs, 1)
        with self.assertRaises(ValueError):
            with budget.reserve(11):
                self.fail('oversize admitted')
