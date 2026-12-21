from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from memory_contract import address_relation, compare_views, expected_cycle, port_combinations

A = ['A-1']


def mem(**kw):
    base = dict(depth=16, width=8, bankCount=1, ports=[dict(id='R', kind='r'), dict(id='W', kind='w')], collisionRules=[])
    base.update(kw)
    return base


def rule(result, **kw):
    return dict(portPair=['R', 'W'], addressRelation='same_address', readResult=result, sourceAnchors=A, **kw)


CYCLE = [dict(port='W', op='write', address=3, data=0x34), dict(port='R', op='read', address=3)]


class ExpectedTests(unittest.TestCase):
    def run_rule(self, result, **kw):
        return expected_cycle(mem(collisionRules=[rule(result)] if result else []), {3: 0x12}, CYCLE, **kw)

    def test_old_new_no_change_are_distinguished(self):
        self.assertEqual(self.run_rule('old')['reads']['R'], ('value', 0x12))
        self.assertEqual(self.run_rule('new')['reads']['R'], ('value', 0x34))
        self.assertEqual(self.run_rule('no_change', previous_output=0x99)['reads']['R'], ('value', 0x99))
        self.assertEqual(self.run_rule('no_change')['reads']['R'][0], 'unknown')
        self.assertEqual(self.run_rule('old')['post'][3], ('value', 0x34))   # memory update is judged apart from the read

    def test_missing_or_unsourced_rule_is_unknown_not_guessed(self):
        out = self.run_rule(None)
        self.assertEqual(out['reads']['R'][0], 'unknown')
        self.assertEqual(out['notes'][0]['kind'], 'read_result_missing')
        unsourced = mem(collisionRules=[dict(rule('new'), sourceAnchors=[])])
        self.assertEqual(expected_cycle(unsourced, {3: 0x12}, CYCLE)['reads']['R'][0], 'unknown')
        self.assertEqual(self.run_rule('undefined')['reads']['R'][0], 'undefined')

    def test_mask_keeps_unmasked_bits_and_partial_write_needs_pre(self):
        w = [dict(port='W', op='write', address=1, data=0xFF, mask=0x0F)]
        self.assertEqual(expected_cycle(mem(), {1: 0xA0}, w)['post'][1], ('value', 0xAF))
        self.assertEqual(expected_cycle(mem(), {}, w)['post'][1][0], 'unknown')

    def test_overlapping_writes_need_a_sourced_priority(self):
        m = mem(ports=[dict(id='W1', kind='w'), dict(id='W2', kind='w')])
        acc = [dict(port='W1', op='write', address=2, data=0x11), dict(port='W2', op='write', address=2, data=0x22)]
        out = expected_cycle(m, {2: 0}, acc)
        self.assertEqual(out['post'][2][0], 'unknown')
        self.assertEqual(out['notes'][0]['kind'], 'write_priority_missing')
        m['collisionRules'] = [dict(portPair=['W1', 'W2'], addressRelation='same_address', priority='W2', sourceAnchors=A)]
        self.assertEqual(expected_cycle(m, {2: 0}, acc)['post'][2], ('value', 0x22))
        disjoint = [dict(acc[0], mask=0x0F), dict(acc[1], mask=0xF0)]
        self.assertEqual(expected_cycle(mem(ports=m['ports']), {2: 0}, disjoint)['post'][2], ('value', 0x21))

    def test_different_domains_collide_as_undefined(self):
        acc = [dict(CYCLE[0], domain='a'), dict(CYCLE[1], domain='b')]
        out = expected_cycle(mem(collisionRules=[rule('new')]), {3: 0x12}, acc)
        self.assertEqual(out['reads']['R'][0], 'undefined')

    def test_invalid_input_is_rejected(self):
        for bad in (dict(port='X', op='read', address=0), dict(port='R', op='read', address=16),
                    dict(port='W', op='write', address=0, data=256)):
            with self.assertRaises(ValueError):
                expected_cycle(mem(), {}, [bad])
        with self.assertRaises(ValueError):
            expected_cycle(mem(depth=0), {}, [])
        with self.assertRaises(ValueError):
            expected_cycle(mem(bankCount=3), {}, [])


class CombinationTests(unittest.TestCase):
    def test_bank_relation_needs_a_stated_mapping(self):
        banked = mem(bankCount=4)
        self.assertEqual(address_relation(banked, 1, 5), 'unknown')
        self.assertEqual(address_relation(dict(banked, addressMapping='low_bits'), 1, 5), 'different_address_same_bank')
        self.assertEqual(address_relation(dict(banked, addressMapping='high_bits'), 1, 5), 'different_bank')
        self.assertEqual(address_relation(banked, 2, 2), 'same_address')
        with self.assertRaises(ValueError):
            address_relation(banked, 0, 16)

    def test_port_combinations(self):
        single = {(c['portPair'][0], c['portPair'][1], c['addressRelation']) for c in port_combinations(mem())}
        self.assertEqual(single, {('R', 'W', 'same_address'), ('R', 'W', 'different_address_same_bank')})
        self.assertEqual({c['addressRelation'] for c in port_combinations(mem(bankCount=2))}, {'same_address', 'unknown'})
        rw = mem(ports=[dict(id='P', kind='rw')])
        self.assertEqual(port_combinations(rw)[0]['portPair'], ['P', 'P'])


class CompareTests(unittest.TestCase):
    def test_spec_macro_rtl_rows_and_staleness(self):
        cycle = expected_cycle(mem(collisionRules=[rule('old')]), {3: 0x12}, CYCLE)
        obs = dict(macro=dict(snapshot='S1', profile='P', reads={'R': 0x12}, post={3: 0x34}),
                   rtl=dict(snapshot='S1', profile='P', reads={'R': 0x34}),
                   old=dict(snapshot='S0', profile='P', reads={'R': 0x12}))
        rows = {(r['source'], r['kind'], r['key']): r['status'] for r in compare_views(mem(), cycle, obs, 'S1', 'P')['rows']}
        self.assertEqual(rows[('macro', 'read', 'R')], 'match')
        self.assertEqual(rows[('rtl', 'read', 'R')], 'mismatch')
        self.assertEqual(rows[('rtl', 'memory', 3)], 'not_observed')
        self.assertEqual(rows[('old', 'read', 'R')], 'stale')

    def test_unknown_expectation_is_never_a_match(self):
        cycle = expected_cycle(mem(), {3: 0x12}, CYCLE)
        rows = compare_views(mem(), cycle, dict(rtl=dict(reads={'R': 0x12})))['rows']
        self.assertEqual([r['status'] for r in rows if r['kind'] == 'read'], ['unknown'])


if __name__ == '__main__':
    unittest.main()
