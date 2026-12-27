from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from boolean_trace_check import check_assignment, check_four_state, check_hypothetical_assignment


class BooleanTraceCheckTest(unittest.TestCase):
    def test_case_equality_and_four_state_literals(self):
        self.assertEqual(check_four_state("a === 1'bx", "q=1", "assign q = a === 1'bx;")['status'],
                         'consistent_when_guard_true')
        self.assertEqual(check_four_state("a === 1'bz", "q=1'bz", "assign q = a;")['status'],
                         'consistent_when_guard_true')
        self.assertEqual(check_four_state("a === 1'bx", "q=1'bx", "assign q = a == 1'bx;")['status'],
                         'consistent_when_guard_true')
        bad = check_four_state("a === 1'bz", 'q=1', "assign q = a === 1'bx;")
        self.assertEqual((bad['status'], bad['actual']), ('counterexample_four_state', '0'))
        self.assertEqual(check_assignment('1', 'q=1', "assign q = a === 1'bx;")['status'], 'unknown')
        result = check_hypothetical_assignment("a === 1'bx", "q=1", "assign ready = a === 1'bx;",
                                               'continuous_statement', True)
        self.assertEqual(result['fourState']['status'], 'consistent_when_guard_true')

    def test_scalar_bitwise_rtl_and_four_state(self):
        guard = 'empty && rd_en && rst_n'
        source = 'assign rd_accept = rst_n & rd_en & ~empty;'
        self.assertEqual(check_assignment(guard, 'rd_accept=0', source)['status'], 'consistent_two_state')
        self.assertEqual(check_four_state(guard, 'rd_accept=0', source)['status'], 'consistent_when_guard_true')
        self.assertEqual(check_assignment('a && !c', 'q=1', 'assign q = a | b & c;')['status'],
                         'consistent_two_state')
        self.assertEqual(check_assignment('a && !c', 'q=1', 'assign q = (a | b) & c;')['status'],
                         'counterexample_two_state')
        self.assertEqual(check_assignment('a && !b', 'q=1', 'assign q = a ^ b;')['status'],
                         'consistent_two_state')
        self.assertEqual(check_four_state('1', 'q=0', 'assign q = a ^ a;')['status'],
                         'counterexample_four_state')
        self.assertEqual(check_assignment('a', 'q=0', "assign q = a & 8'hff;")['status'], 'unknown')
        self.assertEqual(check_assignment('1', 'q=1', 'assign q = (~0 == 1);')['status'], 'unknown')
        self.assertEqual(check_four_state('1', 'q=0', 'assign q = a & 1;')['status'], 'unknown')

    def test_bitwise_in_specification_condition_is_not_decided(self):
        for guard in ('a & b', 'a | b', 'a ^ b', '~a'):
            self.assertEqual(check_assignment(guard, 'y=1', 'assign y = a | b;')['status'], 'unknown', guard)
            self.assertEqual(check_four_state(guard, 'y=1', 'assign y = a | b;')['status'], 'unknown', guard)
        self.assertEqual(check_assignment('a', 'y=1', 'assign y = a & b;')['status'], 'counterexample_two_state')

    def test_hypothetical_target_mapping_and_negative_conditions(self):
        good = check_hypothetical_assignment('empty && rd_en', 'rd_accept=0',
                                             'ready = rd_en && !empty', 'continuous_expression', True)
        self.assertEqual(good['assumedTarget'], dict(spec='rd_accept', rtl='ready'))
        self.assertEqual(good['status'], 'consistent_two_state')
        self.assertEqual(good['fourState']['status'], 'consistent_when_guard_true')
        bad = check_hypothetical_assignment('empty && rd_en', 'rd_accept=0',
                                            'assign ready = rd_en;', 'continuous_statement')
        self.assertEqual(bad['status'], 'counterexample_two_state')
        unknown = check_hypothetical_assignment('1', 'q=1', 'ready <= a', 'other')
        self.assertEqual(unknown['status'], 'unknown')
        four = check_hypothetical_assignment('1', 'q=1', 'assign ready = a || !a;',
                                             'continuous_statement', True)
        self.assertEqual(four['fourState']['status'], 'counterexample_four_state')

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

    def test_four_state_exposes_unknown_not_seen_in_two_state(self):
        source = 'assign q = a || !a;'
        self.assertEqual(check_assignment('1', 'q=1', source)['status'], 'consistent_two_state')
        result = check_four_state('1', 'q=1', source)
        self.assertEqual((result['status'], result['inputs'], result['actual']),
                         ('counterexample_four_state', {'a': 'x'}, 'x'))

    def test_four_state_dominance_and_unknown_guard(self):
        result = check_four_state('a', 'q=0', 'assign q = a && 0;')
        self.assertEqual(result['status'], 'consistent_when_guard_true')
        self.assertEqual(result['unknownGuards'], 2)
        self.assertEqual(check_four_state('1', 'q=0', 'assign q = a == b;')['status'],
                         'counterexample_four_state')
        self.assertEqual(check_four_state('1', 'q=0', 'assign q = q;')['status'], 'unknown')
        self.assertEqual(check_four_state('1', 'q=0', 'assign q = '+
            ' || '.join('a'+str(i) for i in range(7))+';')['status'], 'unknown')
