import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.elaborated_design import reresolution_candidates


class ReresolutionIndexTest(unittest.TestCase):
    def test_candidates_are_sorted_and_never_auto_replaced(self):
        old = dict(items=[dict(path='old', module='fifo'), dict(path='missing', module=None)])
        new = [dict(path='z', module='fifo'), dict(path='a', module='fifo'), dict(path='other', module='x')]
        rows = reresolution_candidates(old, new)
        self.assertEqual(rows[0]['candidates'], ['a', 'z'])
        self.assertFalse(rows[0]['autoReplaced'])
        self.assertEqual(rows[1]['status'], 'unresolved')
