import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.dft_contract_exploration import explore
from sael.analysis.dft_exploration_preview import preview_dft


class DftExplorationPreviewTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(snapshot='S1', profile='P1', specVersion='V1',
                         testModes=[dict(id='SCAN', entryConditions=['enter'], exitConditions=['exit'],
                                         scanEnableRule='shift', clockRefs=['TCK'], resetRules=['RST'],
                                         allowedFunctionalOperations=['read'], sourceAnchors=['A1'])],
                         memoryTests=[dict(id='MB', modeRef='SCAN', startEvent='start', doneEvent='done',
                                           repairPolicy='repair', resultRule='result', sourceAnchors=['A2'])])
        self.model = SimpleNamespace(profile='P1', by_kind={'VerificationObligation': [
            dict(id='OB1', kind='VerificationObligation', snapshotId='S1', profileId='P1', specVersion='V1')]})

    def preview(self, **kw):
        return preview_dft(self.spec, self.model, table_id='T', snapshot='S1', profile='P1',
                           spec_version='V1', **kw)

    def test_families_registration_and_obligation_mapping(self):
        initial = explore(self.spec)
        cid = initial['candidates'][0]['id']
        self.spec['obligationLinks'] = [dict(candidateId=cid, obligationId='OB1')]
        result = self.preview()
        self.assertEqual({c['family'] for c in result['exploration']['candidates']},
                         {'mode_entry_exit', 'scan_enable_clock_reset', 'mbist_start_functional',
                          'done_repair', 'fail_recovery'})
        self.assertIn(cid, result['registrations'])
        self.assertTrue(result['interactions'])
        self.assertEqual(result['mapping']['counts']['mapped'], 1)
        self.assertFalse(result['behaviorVerified'])

    def test_scope_exclusions_and_old_dispositions(self):
        ids = [c['id'] for c in explore(self.spec)['candidates']]
        self.spec['dispositions'] = [
            dict(candidateId=ids[0], status='not_applicable', reason='excluded', sourceAnchorRefs=['A3'],
                 snapshot='S1', profile='P1', specVersion='V1'),
            dict(candidateId=ids[1], status='explored', evidenceRefs=['E1'],
                 snapshot='S1', profile='P1', specVersion='V0')]
        result = self.preview(page_size=1)
        self.assertIn(ids[0], result['outOfScope'])
        self.assertEqual(result['exploration']['counts']['stale'], 1)
        self.assertEqual(result['exploration']['counts']['explored'], 0)
        self.assertEqual(preview_dft(self.spec, self.model, table_id='T', snapshot='S2',
                                     profile='P1', spec_version='V1')['status'], 'stale')
        with self.assertRaises(ValueError):
            self.preview(cursor=dict(result['cursor'], revision='old'))


if __name__ == '__main__':
    unittest.main()
