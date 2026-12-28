"""Stable Core-issued IDs for draft rows."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from sael.verification.pattern_editor_ids import issue_row_id


class PatternEditorIdsTest(unittest.TestCase):
    def test_preserves_deleted_and_base_ids(self):
        pattern = {'stimulus': [{'id': 'ST-01'}], 'expected': [{'id': 'CP-04'}]}
        self.assertEqual(issue_row_id(pattern, 'stimulus', ['ST-03']), 'ST-04')
        self.assertEqual(issue_row_id(pattern, 'expected', []), 'CP-05')
        self.assertEqual(pattern['expected'], [{'id': 'CP-04'}])

    def test_invalid_requests(self):
        for kind, issued in [('other', []), ('expected', None), ('stimulus', [1])]:
            with self.assertRaises(ValueError):
                issue_row_id({}, kind, issued)


if __name__ == '__main__':
    unittest.main()
