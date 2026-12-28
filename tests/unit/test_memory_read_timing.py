import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.memory_contract import comparison_payload


class MemoryReadTimingTest(unittest.TestCase):
    def setUp(self):
        self.memory = dict(depth=8, width=8, bankCount=1, sourceAnchors=['MEM'],
            ports=[dict(id='R', kind='r', domainRef='clk', readLatency=2)])
        self.accesses = [dict(port='R', op='read', address=3, acceptCycle=10, consumeCycle=13)]
        self.obs = dict(rtl=dict(snapshot='S', profile='P', reads={'R': 0x12},
            readTiming={'R': dict(acceptCycle=10, presentCycle=11, consumeCycle=13)}))

    def payload(self, **kw):
        return comparison_payload(self.memory, {3: 0x12}, self.accesses, self.obs, 'S', 'P', **kw)

    def test_value_match_does_not_hide_latency_mismatch(self):
        p = self.payload()
        self.assertEqual(p['rows'][0]['status'], 'match')
        self.assertEqual(p['readTiming'][0]['presentCycle'], 12)
        self.assertEqual([r['status'] for r in p['timingRows']], ['match', 'mismatch', 'match'])

    def test_stale_missing_and_invalid_consume_are_separate(self):
        self.obs['rtl']['snapshot'] = 'OLD'
        self.assertEqual({r['status'] for r in self.payload()['timingRows']}, {'stale'})
        self.obs['rtl']['snapshot'] = 'S'
        self.obs['rtl']['readTiming']['R'].pop('presentCycle')
        self.accesses[0]['consumeCycle'] = 11
        p = self.payload()
        self.assertEqual(p['readTiming'][0]['status'], 'consume_before_present')
        self.assertEqual([r['status'] for r in p['timingRows']], ['match', 'not_observed', 'unknown'])

    def test_unknown_latency_preserves_known_acceptance(self):
        self.memory['ports'][0]['readLatency'] = None
        p = self.payload()
        self.assertEqual(p['readTiming'][0]['acceptCycle'], 10)
        self.assertIsNone(p['readTiming'][0]['presentCycle'])
        self.assertEqual(p['timingRows'][1]['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
