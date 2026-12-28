import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from sael.core.memory_contract import expected_cycle
from sael.analysis.memory_analysis_preview import preview_memory
from unit.test_memory_contract_model import memory, port, rule


class PartialWritePriorityTest(unittest.TestCase):
    def setUp(self):
        self.records = [memory(), port('P-A'), port('P-B'), rule(operationPair=['write', 'write'],
            priority='P-B', maskRelation='overlap')]
        self.accesses = [dict(port='P-A', op='write', address=3, data=0x11223344, mask=3),
                         dict(port='P-B', op='write', address=3, data=0xAABBCCDD, mask=6)]
        self.scope = dict(scope='bit', snapshotId='SNAP-1', profileId='p1', sourceAnchors=['SCOPE'])

    def preview(self, scope=None):
        return preview_memory(self.records, 'MEM-1', snapshot_id='SNAP-1', profile_id='p1',
                              accesses=self.accesses, pre={3: 0xFFFFFFFF},
                              priority_scopes={'COL-1': scope} if scope else None)

    def test_bit_and_port_priority_are_distinct(self):
        bit = self.preview(self.scope)['cycle']['post'][3]
        port_result = self.preview(dict(self.scope, scope='port'))['cycle']['post'][3]
        self.assertEqual(bit, ('value', 0xFFBBCC44))
        self.assertEqual(port_result, ('value', 0xFFBBCCFF))

    def test_missing_or_stale_scope_does_not_choose_winner(self):
        for scope in (None, dict(self.scope, snapshotId='old'), dict(self.scope, sourceAnchors=[])):
            result = self.preview(scope)
            self.assertEqual(result['cycle']['post'][3][0], 'unknown')
            self.assertEqual(result['cycle']['notes'][0]['kind'], 'write_priority_scope_missing')

    def test_full_coverage_without_pre(self):
        m = dict(depth=8, width=8, bankCount=1, ports=[dict(id='A', kind='w', domainRef='C', writeMaskGranularity=1),
            dict(id='B', kind='w', domainRef='C', writeMaskGranularity=1)], collisionRules=[])
        accesses = [dict(port='A', op='write', address=0, data=0x0F, mask=0x0F),
                    dict(port='B', op='write', address=0, data=0xF0, mask=0xF0)]
        self.assertEqual(expected_cycle(m, {}, accesses)['post'][0], ('value', 0xFF))


if __name__ == '__main__':
    unittest.main()
