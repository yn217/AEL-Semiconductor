import unittest

import high_order_exploration as exploration


class HighOrderResourceIdentityTests(unittest.TestCase):
    def test_skeleton_order_uses_stable_catalog_ids(self):
        for kind in ('simultaneous_k', 'ordered_k'):
            self.assertEqual(exploration.skeleton_at(kind, ['b', 'a'], 4, 1, 5),
                             exploration.skeleton_at(kind, ['a', 'b'], 4, 1, 5))
            with self.assertRaises(ValueError):
                exploration.skeleton_at(kind, ['a', 'a'], 4, 0, 5)

    def test_resource_identity_is_derived_from_values_not_occurrence_labels(self):
        axes = {'o2': ['R1', 'R2'], 'o1': ['R1'], 'o3': ['R2']}
        first = exploration.resource_case_at(axes, 0)
        self.assertEqual(first['relations'], [dict(left='o1', right='o2', kind='same'),
                                              dict(left='o1', right='o3', kind='distinct'),
                                              dict(left='o2', right='o3', kind='distinct')])
        last = exploration.resource_case_at(axes, 1)
        self.assertEqual(last['relations'][-1]['kind'], 'same')
        self.assertFalse(last['evaluated'])
        with self.assertRaises(ValueError):
            exploration.resource_case_at(axes, 2)
        with self.assertRaises(ValueError):
            exploration.resource_case_at({'o1': [True]}, 0)
