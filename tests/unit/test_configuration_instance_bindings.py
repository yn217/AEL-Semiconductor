import unittest

from configuration_exploration import explore


class ConfigurationInstanceBindingTests(unittest.TestCase):
    def test_missing_bindings_do_not_prove_identical_instances(self):
        instances = [dict(id='u0', definitionRef='fifo'), dict(id='u1', definitionRef='fifo', bindings={})]
        candidate = explore([], instances=instances)['candidates'][0]
        self.assertEqual(candidate['explorationStatus'], 'undetermined')
        self.assertEqual(candidate['undeterminedReason'], 'instance_bindings_undefined')
        self.assertEqual(candidate['legalStatus'], 'unknown')

    def test_known_bindings_remain_distinct(self):
        instances = [dict(id='u0', definitionRef='fifo', bindings={'D': 1}),
                     dict(id='u1', definitionRef='fifo', bindings={'D': 3})]
        candidate = explore([], instances=instances)['candidates'][0]
        self.assertEqual(candidate['explorationStatus'], 'unexplored')
        self.assertEqual(candidate['instanceBindings']['u1'], {'D': 3})
