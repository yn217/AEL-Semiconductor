import unittest

from semantic_graph import _check_condition


class SemanticConditionBoundsTest(unittest.TestCase):
    def test_deep_and_cyclic_conditions_are_rejected(self):
        atom = dict(op="ATOM", ref="reset")
        self.assertTrue(_check_condition(dict(op="AND", args=[atom, atom])))
        condition = atom
        for _ in range(70):
            condition = dict(op="NOT", args=[condition])
        self.assertFalse(_check_condition(condition))
        cycle = dict(op="NOT")
        cycle["args"] = [cycle]
        self.assertFalse(_check_condition(cycle))
