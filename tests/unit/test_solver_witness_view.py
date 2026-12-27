from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.solver_witness_view import project_witness


class SolverWitnessViewTests(unittest.TestCase):
    def setUp(self):
        self.payload = dict(kind='gap', variables=dict(x=dict(type='Int', min=0, max=7)),
                            domain=[], assumptions=[], queries=['x < 3', 'x > 3'])
        self.result = dict(taskId='T', status='sat', scope='condition_only', snapshotId='S', profileId='P',
                           witness=[dict(variableId='x', type='Int', value=3, time=0)])

    def test_validated_solver_lane(self):
        original = deepcopy(self.result)
        view = project_witness(self.payload, self.result)
        self.assertEqual(view['status'], 'sat')
        self.assertEqual(view['table']['rows'], [dict(time=0, x=3)])
        self.assertEqual(view['table']['lane'], 'solver_witness')
        self.assertFalse(view['table']['simulated'])
        self.assertFalse(view['table']['evidence'])
        self.assertEqual(self.result, original)

    def test_invalid_values_types_times_and_duplicates_are_rejected(self):
        row = self.result['witness'][0]
        for rows in ([dict(row, value=2)], [dict(row, value=8)], [dict(row, type='Bool')],
                     [dict(row, time=1)], [row, row], [dict(row, time=True)]):
            with self.subTest(rows=rows):
                view = project_witness(self.payload, dict(self.result, witness=rows))
                self.assertEqual(view['status'], 'error')
                self.assertIsNone(view['table'])

    def test_public_table_rejects_invalid_typed_witness(self):
        from sael.analysis.solver_reachability import witness_table
        self.assertIsNotNone(witness_table(self.payload, self.result))
        invalid = dict(self.result, witness=[dict(variableId='x', type='Int', value=2, time=0)])
        self.assertIsNone(witness_table(self.payload, invalid))

    def test_non_sat_has_no_table(self):
        self.assertIsNone(project_witness(self.payload, dict(self.result, status='timeout'))['table'])

    def test_stale_context_has_no_table(self):
        for key in ('snapshotId', 'profileId', 'solverVersion', 'inputDigest'):
            with self.subTest(key=key):
                view = project_witness(dict(self.payload, **{key: 'old'}), dict(self.result, **{key: 'new'}))
                self.assertEqual(view['status'], 'stale')
                self.assertIsNone(view['table'])

    def test_temporal_trace_replays_transition(self):
        payload = dict(kind='reachability', states=dict(x=dict(type='Int', min=0, max=2)), inputs={},
                       initial=['x == 0'], transition=['next_x == x + 1'], target='x == 1', bound=1,
                       assumptions=[])
        rows = [dict(variableId='x', type='Int', value=i, time=i) for i in range(2)]
        result = dict(self.result, witness=rows)
        self.assertEqual(project_witness(payload, result)['table']['rows'], [dict(time=0, x=0), dict(time=1, x=1)])
        result['witness'][1]['value'] = 2
        self.assertEqual(project_witness(payload, result)['status'], 'error')
