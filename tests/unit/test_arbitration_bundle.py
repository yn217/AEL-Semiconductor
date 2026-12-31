import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from unit.test_arbitration_contract_model import fixture
from sael.source.arbitration_bundle import build_arbitration_bundle


def bundle(records, grants=('GR-AWA-001',), snapshot='SNAP-PROVISIONAL'):
    return build_arbitration_bundle(records, 'ARB-AWA-AW', grants, snapshot_id=snapshot, profile='default')


class ArbitrationBundleTests(unittest.TestCase):
    def test_preserves_unknowns_and_draft_without_mutating_input(self):
        records = fixture()
        original = copy.deepcopy(records)
        result = bundle(records)
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual(result['fairness']['bound'], {'state': 'unknown'})
        self.assertEqual(result['grants'][0]['approval'], 'draft')
        result['arbiter']['requesterRefs'].append('REQ-OTHER')
        self.assertEqual(records, original)
        self.assertFalse(result['behaviorVerified'])

    def test_same_instance_other_arbiter_cannot_supply_requester(self):
        records = fixture()
        other = copy.deepcopy(records[0])
        other.update(id='ARB-OTHER', requesterRefs=['REQ-OTHER'], fairnessRef={'state': 'unknown'})
        records.append(other)
        records[2]['requesterRef'] = 'REQ-OTHER'
        self.assertEqual(bundle(records)['reason'], 'grant_requester_outside_arbiter')

    def test_shared_requester_requires_scoped_source_binding(self):
        records = fixture()
        other = copy.deepcopy(records[0])
        other.update(id='ARB-OTHER', fairnessRef={'state': 'unknown'})
        records.append(other)
        self.assertEqual(bundle(records)['reason'], 'grant_arbiter_ambiguous')
        args = dict(snapshot_id='SNAP-PROVISIONAL', profile='default',
                    anchor_ids={r['anchorRef'] for r in records} | {'ANC-1'})
        binding = {'GR-AWA-001': dict(arbiterId='ARB-AWA-AW', snapshotId='SNAP-PROVISIONAL',
                                      profile='default', sourceAnchors=['ANC-1'])}
        result = build_arbitration_bundle(records, 'ARB-AWA-AW', ['GR-AWA-001'], grant_bindings=binding, **args)
        self.assertEqual(result['status'], 'candidate')
        binding['GR-AWA-001']['snapshotId'] = 'OLD'
        self.assertEqual(build_arbitration_bundle(records, 'ARB-AWA-AW', ['GR-AWA-001'],
                         grant_bindings=binding, **args)['reason'], 'grant_binding_unresolved')

    def test_scope_and_duplicate_grants(self):
        self.assertEqual(bundle(fixture(), snapshot='OTHER')['status'], 'blocked')
        self.assertEqual(bundle(fixture(), grants=('GR-AWA-001', 'GR-AWA-001'))['reason'], 'duplicate_grant')


if __name__ == '__main__':
    unittest.main()
