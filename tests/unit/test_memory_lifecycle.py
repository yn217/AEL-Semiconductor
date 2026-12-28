import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.memory_contract import comparison_payload


class MemoryLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.memory = dict(depth=16, width=8, bankCount=1, sourceAnchors=['MEM'], ports=[
            dict(id='W', kind='w', domainRef='clk'), dict(id='R', kind='r', domainRef='clk', readLatency=1)])
        self.accesses = [dict(port='W', op='write', address=2, data=0x34),
                         dict(port='R', op='read', address=3, acceptCycle=4)]
        self.policy = dict(snapshotId='S', profileId='P', event='reset', reset=dict(kind='constant', value=0),
                           sourceAnchors=['RESET'], accessOrder='suppress')

    def payload(self):
        return comparison_payload(self.memory, {2: 0x12, 3: 0x56}, self.accesses, {}, 'S', 'P', lifecycle=self.policy)

    def test_reset_suppression_and_access_after_reset(self):
        p = self.payload()
        self.assertEqual([r['value'] for r in p['post']], [0, 0])
        self.assertEqual(p['reads'], [])
        self.assertEqual(p['readTiming'], [])
        self.assertIn('RESET', p['anchorRefs'])
        self.policy['accessOrder'] = 'after'
        p = self.payload()
        self.assertEqual([r['value'] for r in p['post']], [0x34, 0])
        self.assertEqual(p['reads'][0]['value'], 0)

    def test_retention_image_and_unknown_order(self):
        self.policy.update(reset=dict(kind='retain'))
        self.assertEqual([r['value'] for r in self.payload()['post']], [0x12, 0x56])
        self.policy.update(event='initialize', initial=dict(kind='image', words={'2': 7}), accessOrder='suppress')
        p = self.payload()
        self.assertEqual([(r['state'], r['value']) for r in p['post']], [('value', 7), ('unknown', None)])
        self.policy.pop('accessOrder')
        p = self.payload()
        self.assertEqual(p['post'][0]['state'], 'unknown')
        self.assertEqual(p['reads'][0]['state'], 'unknown')
        self.assertEqual(p['readTiming'][0]['status'], 'acceptance_unknown')

    def test_stale_and_invalid_image_rejected(self):
        self.policy['snapshotId'] = 'OLD'
        with self.assertRaisesRegex(ValueError, 'scope mismatch'):
            self.payload()
        self.policy.update(snapshotId='S', event='initialize', initial=dict(kind='image', words={'16': 1}))
        with self.assertRaisesRegex(ValueError, 'image word'):
            self.payload()


if __name__ == '__main__':
    unittest.main()
