import unittest

from assignment_progress import AssignmentProgress


class AssignmentProgressTests(unittest.TestCase):
    def test_copy_and_duplicates(self):
        progress = AssignmentProgress(18, [0, 7, 8, 17, 7])
        snapshot = progress.copy()
        progress.update([1, 8])
        self.assertEqual(list(snapshot), [0, 7, 8, 17])
        self.assertEqual(list(progress), [0, 1, 7, 8, 17])
        self.assertEqual(len(progress), 5)
        self.assertNotIn(-1, progress)
        self.assertNotIn(18, progress)

    def test_invalid_indices(self):
        for index in (-1, 8, True, "1"):
            with self.assertRaises(ValueError):
                AssignmentProgress(8, [index])
