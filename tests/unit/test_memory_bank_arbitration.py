import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.core.memory_contract import expected_arbitrated_cycle


class BankArbitrationTest(unittest.TestCase):
    def setUp(self):
        self.memory = dict(depth=16, width=8, bankCount=2, addressMapping='low_interleave',
            ports=[dict(id='A', kind='rw', domainRef='clk'), dict(id='B', kind='rw', domainRef='clk')])
        self.accesses = [dict(port='A', op='write', address=2, data=0x34),
                         dict(port='B', op='read', address=4)]
        self.policy = dict(snapshotId='S', profileId='P', capacityPerBank=1,
                           priority=['B', 'A'], sourceAnchors=['BANK'])

    def evaluate(self):
        return expected_arbitrated_cycle(self.memory, {2: 0x12, 4: 0x56}, self.accesses, self.policy,
                                         snapshot='S', profile='P')

    def test_same_bank_different_addresses_and_distinct_bank(self):
        cycle, arb = self.evaluate()
        self.assertEqual([r['status'] for r in arb['requests']], ['rejected', 'accepted'])
        self.assertEqual(cycle['post'][2], ('value', 0x12))
        self.assertEqual(cycle['reads']['B'], ('value', 0x56))
        self.accesses[1]['address'] = 5
        cycle, arb = self.evaluate()
        self.assertEqual([r['status'] for r in arb['requests']], ['accepted', 'accepted'])
        self.assertEqual(cycle['post'][2], ('value', 0x34))

    def test_missing_priority_and_cross_domain_do_not_guess(self):
        self.policy.pop('priority')
        cycle, arb = self.evaluate()
        self.assertEqual([r['status'] for r in arb['requests']], ['unknown', 'unknown'])
        self.assertEqual(cycle['post'][2][0], 'unknown')
        self.assertEqual(cycle['reads']['B'][0], 'unknown')
        self.memory['ports'][1]['domainRef'] = 'other'
        _, arb = self.evaluate()
        self.assertEqual(arb['requests'][0]['reason'], 'cross_domain_timing_undefined')

    def test_stale_policy_and_unanchored_rule_rejected(self):
        self.policy['snapshotId'] = 'old'
        with self.assertRaises(ValueError):
            self.evaluate()
        self.policy.update(snapshotId='S', sourceAnchors=[])
        with self.assertRaises(ValueError):
            self.evaluate()


if __name__ == '__main__':
    unittest.main()
