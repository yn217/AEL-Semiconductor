import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bounded_solver import reach


class ReachAssumptionSelectionTests(unittest.TestCase):
    def setUp(self):
        self.model = dict(id='R', states=dict(n=dict(type='Int', min=0, max=2)),
                          initial=['n == 0'], transition=['next_n == n + 1'], target='n == 2', bound=2,
                          assumptions=[dict(id='A', expr='next_n != 2', reviewState='approved')])

    def test_only_referenced_assumptions_constrain_the_transition(self):
        self.assertEqual(reach(dict(self.model, assumptionRefs=['A']))['status'], 'unsat')
        result = reach(dict(self.model, assumptionRefs=[]))
        self.assertEqual((result['status'], result['length']), ('sat', 2))

    def test_missing_reference_never_decides(self):
        result = reach(dict(self.model, assumptionRefs=['missing']))
        self.assertEqual((result['status'], result['started']), ('unknown', False))
        self.assertIn('UNRESOLVED_REF', [d['code'] for d in result['diagnostics']])
