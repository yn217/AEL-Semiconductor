from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from sael.analysis.address_space_exploration import explore
from sael.analysis.address_space_exploration_preview import preview_address_space


class AddressSpacePreviewTests(unittest.TestCase):
    def setUp(self):
        self.space = dict(snapshotId='S', profileId='P', specVersion='V', addressBits=8,
                          accessWidths=[2], regions=[dict(id='R', base=4, size=4, targetRef='T',
                          sourceAnchors=['A'], permissions=dict(read=True, write=False))])
        self.model = SimpleNamespace(snapshot_id='S', profile='P', by_kind={'VerificationObligation': [
            dict(id='O', kind='VerificationObligation', snapshotId='S', profileId='P', specVersion='V')]})
        self.args = dict(table_id='T', snapshot='S', profile='P', spec_version='V')

    def test_explicit_links_unknown_and_not_applicable_are_separate(self):
        self.space['regions'][0].update(base=0)
        candidate = next(c for c in explore(self.space)['candidates'] if c['kind'] == 'addr_boundary')
        result = preview_address_space(self.space, self.model, **self.args,
                                       obligation_links=[dict(id='O', candidateRefs=[candidate['id']])])
        self.assertEqual(result['mapping']['mapped'][candidate['id']], ['O'])
        self.assertTrue(result['mapping']['unknown'])
        self.assertTrue(result['mapping']['outOfScope'])
        self.assertFalse(result['behaviorVerified'])
        self.assertTrue(all(not r['verified'] for r in result['decisionRows']))

    def test_scope_and_cursor_are_bound(self):
        self.model.snapshot_id = 'old'
        self.assertEqual(preview_address_space(self.space, self.model, **self.args)['status'], 'stale')
        self.model.snapshot_id = 'S'
        first = preview_address_space(self.space, self.model, **self.args, page_size=1)
        self.assertFalse(first['cursor']['exhausted'])
        self.assertEqual(preview_address_space(self.space, self.model, **dict(self.args, snapshot='old'))['status'], 'stale')
        self.space['resetPolicy'] = 'default'
        with self.assertRaisesRegex(ValueError, 'another plan revision'):
            preview_address_space(self.space, self.model, **self.args, cursor=first['cursor'])
        self.model.by_kind['VerificationObligation'][0]['snapshotId'] = 'old'
        candidate = next(c for c in explore(self.space)['candidates'] if c['kind'] == 'addr_boundary')
        result = preview_address_space(self.space, self.model, **self.args,
                                       obligation_links=[dict(id='O', candidateRefs=[candidate['id']])])
        self.assertEqual(result['mapping']['danglingRefs'][candidate['id']], ['O'])
