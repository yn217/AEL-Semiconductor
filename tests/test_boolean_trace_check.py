from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from boolean_trace_check import check_assignment


class BooleanTraceCheckTest(unittest.TestCase):
    def test_fifo_guard_and_counterexample(self):
        guard = 'empty && rd_en && rst_n'
        good = check_assignment(guard, 'rd_accept=0', 'assign rd_accept = rst_n && rd_en && !empty;')
        self.assertEqual(good['status'], 'consistent_two_state')
        bad = check_assignment(guard, 'rd_accept=0', 'assign rd_accept = rst_n && rd_en;')
        self.assertEqual(bad['status'], 'counterexample_two_state')
        self.assertEqual(bad['inputs'], dict(empty=1, rd_en=1, rst_n=1))

    def test_unknown_conditions_and_unsatisfiable_guard(self):
        for guard, expected, source in (
            ('a && !a', 'q=0', 'assign q = a;'),
            ('a', 'q=0、pointer hold', 'assign q = a;'),
            ('a', 'q=0', 'always_ff @(posedge clk) q <= a;'),
            ('a', 'q=0', "assign q = 1'bx;"),
            ('a', 'q=0', 'assign other = a;'),
            ('a', 'q=0', 'assign q = q && a;'),
            ('a > 2', 'q=0', 'assign q = a;'),
            (' || '.join('a'+str(i) for i in range(9)), 'q=0', 'assign q = a0;'),
        ):
            with self.subTest(guard=guard, source=source):
                self.assertEqual(check_assignment(guard, expected, source)['status'], 'unknown')
