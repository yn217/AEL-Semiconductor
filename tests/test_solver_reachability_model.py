import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from solver_target import classify_expression, classify_task, classify_variable, solve_in_scope


def task(queries, variables=None, **extra):
    return dict(id='T', kind='satisfiability', variables=variables or dict(x=dict(type='Int', min=0, max=7)),
                queries=queries, **extra)


class TargetTests(unittest.TestCase):
    def test_supported_bool_bits_and_int_are_solved(self):
        variables = dict(b=dict(type='Bool'), v=dict(type='Bits', width=4), x=dict(type='Int', min=0, max=7))
        self.assertEqual(classify_variable(variables['v']), [])
        result = solve_in_scope(task(['x >= 4 && b'], variables))
        self.assertEqual(result['status'], 'sat')

    def test_unsupported_operations_are_not_binarized(self):
        for text, code in [('$random == 1', 'DYNAMIC_FUNCTION'), ('f(x) > 2', 'DYNAMIC_FUNCTION'),
                           ('x + 1 > 3', 'UNSUPPORTED_OPERATION'), ('x === 1', 'UNSUPPORTED_OPERATION')]:
            found = classify_expression(text, dict(x=dict(type='Int', min=0, max=7)))
            self.assertEqual(found['status'], 'unsupported', text)
            self.assertEqual(found['issues'][0]['code'], code, text)
            result = solve_in_scope(task([text]))
            self.assertEqual(result['status'], 'unsupported')
            self.assertIsNone(result['witness'])

    def test_four_state_is_unsupported(self):
        variables = dict(v=dict(type='Bits', width=4))
        self.assertEqual(classify_expression("v == 4'b01x1", variables)['issues'][0]['code'], 'FOUR_STATE')
        self.assertEqual(solve_in_scope(task(["v == 4'b01x1"], variables))['status'], 'unsupported')
        self.assertEqual(classify_variable(dict(type='Logic'))[0]['code'], 'FOUR_STATE')

    def test_unknown_widths_types_and_references_are_unknown(self):
        self.assertEqual(classify_variable(dict(type='Bits'))[0]['status'], 'unknown')
        self.assertEqual(classify_variable(dict(type='Bits', width=0))[0]['status'], 'unknown')
        self.assertEqual(classify_variable(dict(type='Bits', width=17))[0]['status'], 'unsupported')
        self.assertEqual(classify_variable(dict(type='Int', min=3, max=1))[0]['status'], 'unknown')
        self.assertEqual(classify_variable(dict())[0]['status'], 'unknown')
        self.assertEqual(solve_in_scope(task(['y == 1']))['status'], 'unknown')

    def test_unapproved_assumptions_are_excluded_and_not_classified(self):
        assumptions = [dict(id='A1', expr='$urandom == 1', reviewState='candidate')]
        found = classify_task(task(['x < 4'], assumptions=assumptions))
        self.assertEqual(found['status'], 'supported')
        self.assertEqual(found['excludedAssumptions'], ['A1'])

    def test_unsupported_takes_precedence_over_unknown_and_bad_kind_is_rejected(self):
        found = classify_task(task(['y == 1', 'x + 1 > 2']))
        self.assertEqual(found['status'], 'unsupported')
        with self.assertRaises(ValueError):
            solve_in_scope(dict(task(['x < 4']), kind='nonsense'))


if __name__ == '__main__':
    unittest.main()
