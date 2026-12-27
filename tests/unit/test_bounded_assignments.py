from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import bounded_assignments


class BoundedAssignmentsTest(unittest.TestCase):
    def test_lazy_submission_and_result_identity(self):
        consumed = []

        def items():
            for n in range(10000):
                consumed.append(n)
                yield n

        with ThreadPoolExecutor(max_workers=2) as pool:
            work = bounded_assignments(pool, lambda n: n * 2, items(), limit=2)
            index, future = next(work)
            self.assertLessEqual(len(consumed), 2)
            self.assertEqual(future.result(), index * 2)
            results = {index: future.result()}
            for index, future in work:
                results[index] = future.result()
        self.assertEqual(len(results), 10000)
        self.assertEqual(results[9999], 19998)

    def test_exceptions_remain_on_future(self):
        def fail(_):
            raise ValueError("fixture")

        with ThreadPoolExecutor(max_workers=1) as pool:
            index, future = next(bounded_assignments(pool, fail, [1], limit=1))
            self.assertEqual(index, 0)
            with self.assertRaisesRegex(ValueError, "fixture"):
                future.result()
            with self.assertRaises(ValueError):
                next(bounded_assignments(pool, fail, [], limit=0))


if __name__ == "__main__":
    unittest.main()
