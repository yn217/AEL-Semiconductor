import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from solver_target import classify_variable, solve_in_scope


class SolverTargetApprovalTests(unittest.TestCase):
    def test_non_bitvector_four_state_declarations_are_not_solved(self):
        for variable in (dict(type='Bool', fourState=True), dict(type='Int', min=0, max=1, state='four')):
            with self.subTest(variable=variable):
                self.assertEqual(classify_variable(variable)[0]['code'], 'FOUR_STATE')
                result = solve_in_scope(dict(kind='satisfiability', variables=dict(x=variable), queries=['x == x']))
                self.assertEqual(result['status'], 'unsupported')
                self.assertIsNone(result['witness'])

    def test_explicitly_unapproved_declarations_are_unknown(self):
        variable = dict(type='Bool', reviewState='candidate')
        self.assertEqual(classify_variable(variable)[0]['code'], 'UNAPPROVED_VARIABLE')
        self.assertEqual(classify_variable(dict(variable, reviewState='approved')), [])
        result = solve_in_scope(dict(kind='satisfiability', variables=dict(x=variable), queries=['x']))
        self.assertEqual(result['status'], 'unknown')
        self.assertIsNone(result['witness'])
