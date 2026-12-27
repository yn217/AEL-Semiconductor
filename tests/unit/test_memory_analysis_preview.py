import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from unit.test_memory_contract_model import memory, port, rule
from sael.analysis.memory_analysis_preview import preview_memory


class MemoryAnalysisPreviewTests(unittest.TestCase):
    def test_read_write_and_timing(self):
        records = [memory(), port('P-A'), port('P-B'),
                   rule(addressRelation='same', maskRelation='not_applicable', writeResult='written')]
        accesses = [dict(port='P-A', op='read', address=3, acceptCycle=4, consumeCycle=6),
                    dict(port='P-B', op='write', address=3, data=52)]
        result = preview_memory(records, 'MEM-1', snapshot_id='SNAP-1', profile_id='p1',
                                accesses=accesses, pre={3: 18})
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual(result['cycle']['reads']['P-A'], ('value', 18))
        self.assertEqual(result['cycle']['post'][3], ('value', 52))
        self.assertEqual(result['readTiming'][0]['presentCycle'], 5)
        self.assertEqual(result['pairs'][0]['addressRelation'], 'same_address')
        self.assertFalse(result['behaviorVerified'])

    def test_missing_write_priority_and_cross_domain(self):
        records = [memory(), port('P-A'), port('P-B'),
                   rule(operationPair=['write', 'write'], priority=None)]
        accesses = [dict(port=p, op='write', address=3, data=1, mask=1) for p in ('P-A', 'P-B')]
        result = preview_memory(records, 'MEM-1', snapshot_id='SNAP-1', profile_id='p1',
                                accesses=accesses, pre={3: 0})
        self.assertEqual(result['diagnostics'][0]['code'], 'PRIORITY_MISSING')
        self.assertEqual(result['pairs'][0]['writePriority']['code'], 'MISSING_WRITE_PRIORITY')
        records[2] = dict(records[2], domainRef='CLK-B')
        result = preview_memory(records, 'MEM-1', snapshot_id='SNAP-1', profile_id='p1',
                                accesses=accesses, pre={3: 0}, common_edge=True)
        self.assertEqual(result['pairs'][0]['domain']['code'], 'CROSS_DOMAIN_COMMON_EDGE')
        self.assertEqual(result['cycle']['post'][3][0], 'undefined')

    def test_stale_and_invalid_access(self):
        records = [memory(), port('P-A'), port('P-B')]
        self.assertEqual(preview_memory(records, 'MEM-1', snapshot_id='other', profile_id='p1')['status'], 'blocked')
        result = preview_memory(records, 'MEM-1', snapshot_id='SNAP-1', profile_id='p1',
                                accesses=[dict(port='P-A', op='read', address=256)])
        self.assertEqual(result['reason'], 'invalid_access')


if __name__ == '__main__':
    unittest.main()
