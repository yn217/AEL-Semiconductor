import unittest

from sael.analysis.change_workbench import classify


class ConstraintRemovalTests(unittest.TestCase):
    def test_removed_reset_and_clock_constraints_remain_candidates(self):
        before = dict(content='old', normalized='old', text='On reset, hold state until clock rises')
        after = dict(content='new', normalized='new', text='Hold state')
        kinds = classify(before, after)
        self.assertIn('CHG-015', kinds)
        self.assertIn('CHG-016', kinds)
        self.assertIn('CHG-024', kinds)


if __name__ == '__main__':
    unittest.main()
