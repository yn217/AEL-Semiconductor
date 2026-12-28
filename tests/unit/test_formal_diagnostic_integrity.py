import unittest
from unittest.mock import patch

from formal_solver import _diagnose, solve


class FormalDiagnosticIntegrityTests(unittest.TestCase):
    def test_contradictory_background_is_identified_for_audit_and_query(self):
        a = dict(op='var', name='a')
        not_a = dict(op='not', args=[a])
        request = dict(kind='diagnose', types={'a': {'kind': 'bool'}}, assumptions=[a, not_a],
                       query=dict(op='lit', type={'kind': 'bool'}, value=True))
        result = solve(request)
        self.assertEqual(result['result'], 'UNSAT')
        self.assertEqual(result['assumptionStatus'], 'inconsistent')
        self.assertEqual(result['coreIndices'], [0, 1])
        self.assertEqual(result['sensitivity'], ['SAT', 'SAT'])

    def test_query_unsat_does_not_imply_inconsistent_assumptions(self):
        a = dict(op='var', name='a')
        result = solve(dict(kind='diagnose', types={'a': {'kind': 'bool'}}, assumptions=[a],
                            query=dict(op='not', args=[a])))
        self.assertEqual((result['result'], result['assumptionStatus']), ('UNSAT', 'consistent'))
        self.assertEqual(result['sensitivity'], ['SAT'])

    def test_expired_diagnostic_does_not_report_unsat(self):
        request = dict(kind='diagnose', types={}, assumptions=[], timeoutMs=1,
                       query=dict(op='lit', type={'kind': 'bool'}, value=True))
        with patch('sael.analysis.formal_solver.time.monotonic', side_effect=[0, 1]):
            result = _diagnose(request)
        self.assertEqual((result['result'], result['assumptionStatus']), ('TIMEOUT', 'unknown'))
        self.assertEqual(result['coreIndices'], [])


if __name__ == '__main__':
    unittest.main()
