import unittest

from interface_contract_exploration import explore


class InterfacePairIdentityTests(unittest.TestCase):
    def test_channel_input_order_does_not_change_pair_identity_or_clause(self):
        channels = [dict(id=n, profile='P', features=['ordering']) for n in ('B', 'A')]
        clauses = {'A+B': {'first_before_second': {'accept': dict(value='A first', sourceAnchors=['R'])}}}
        def pairs(items):
            return {i['id']: i for i in items if i['category'] == 'multi_channel_order'}
        a = pairs(explore(channels, 'P', pair_clauses=clauses))
        b = pairs(explore(list(reversed(channels)), 'P', pair_clauses=clauses))
        self.assertEqual(a, b)
        self.assertEqual(a['A+B:multi_channel_order:first_before_second']['expectations']['accept']['value'],
                         'A first')

    def test_unknown_pair_clauses_are_not_silently_discarded(self):
        channels = [dict(id=n, profile='P', features=['ordering']) for n in ('A', 'B')]
        for clauses in ({'B+A': {}}, {'A+C': {}}, {'A+B': {'unknown_order': {}}}):
            with self.assertRaises(ValueError):
                explore(channels, 'P', pair_clauses=clauses)
