import unittest

from sael.core.gui_acceptance_gate import find_duplicate_obligations


class ObligationDuplicateTest(unittest.TestCase):
    def test_structured_expectations_are_compared_without_merging(self):
        rows = [
            dict(obligationId="A", componentId="grid", precondition={"a": 1, "b": 2}, expected=["focus"]),
            dict(obligationId="B", componentId="grid", precondition={"b": 2, "a": 1}, expected=["focus"]),
            dict(obligationId="C", componentId="grid", precondition={"a": 1}, expected=["focus"]),
        ]
        self.assertEqual(find_duplicate_obligations(rows), [["A", "B"]])
        self.assertEqual(len(rows), 3)


if __name__ == "__main__":
    unittest.main()
