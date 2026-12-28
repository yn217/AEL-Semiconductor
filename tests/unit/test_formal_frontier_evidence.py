import hashlib
import unittest

import z3
from formal_solver import solve


class FormalFrontierEvidenceTests(unittest.TestCase):
    def test_dead_end_retains_reproducible_frontier_check(self):
        true = dict(op='lit', type={'kind': 'bool'}, value=True)
        false = dict(op='lit', type={'kind': 'bool'}, value=False)
        result = solve(dict(kind='bmc', types={'s': {'kind': 'bool'}}, state=['s'],
                            bound=3, initial=true, transition=false, bad=false))
        self.assertEqual((result['result'], result['firstUnreachableDepth']), ('UNSAT', 1))
        frontier = result['frontierCheck']
        self.assertEqual((frontier['depth'], frontier['result']), (1, 'UNSAT'))
        self.assertEqual(frontier['digest'], hashlib.sha256(frontier['smtlib'].encode()).hexdigest())
        independent = z3.Solver()
        independent.from_string(frontier['smtlib'])
        self.assertEqual(independent.check(), z3.unsat)
        self.assertEqual([q['depth'] for q in result['smtQueries']], [0])


if __name__ == '__main__':
    unittest.main()
