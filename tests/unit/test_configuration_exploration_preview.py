import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.configuration_exploration_preview import preview_configuration


class ConfigurationPreviewTests(unittest.TestCase):
    def setUp(self):
        self.params = [dict(id='DEPTH', legalDomain=dict(min=1, max=16), defaultValue=8)]
        self.model = SimpleNamespace(profile='p', by_kind={'VerificationObligation': [
            dict(id='OB1', profileId='p', snapshotId='s'),
            dict(id='OB2', profileId='p', snapshotId='old')]})
        self.links = [dict(id='OB1', parameterRefs=['DEPTH']), dict(id='OB2', parameterRefs=['DEPTH'])]

    def run_preview(self, **kw):
        return preview_configuration(self.params, [dict(id='C', forbidden=[dict(DEPTH=0)])],
                                     [dict(id='u0', definitionRef='fifo', bindings=dict(DEPTH=1)),
                                      dict(id='u1', definitionRef='fifo', bindings=dict(DEPTH=3))],
                                     self.links, self.model, table_id='T', snapshot_id='s', profile_id='p', **kw)

    def test_registration_and_scoped_obligations(self):
        result = self.run_preview()
        candidates = {c['id']: c for c in result['candidates']}
        self.assertEqual(candidates['cfg:DEPTH:non_power_of_two']['bindings'], dict(DEPTH=3))
        self.assertEqual(candidates['cfg:DEPTH:below_min']['legalStatus'], 'illegal')
        self.assertIn('OB2', result['rejectedObligationIds'])
        self.assertTrue(result['decisionRows'])
        self.assertTrue(result['interactions'])
        self.assertIn('OB1', result['mapping']['mapped']['cfg:DEPTH:min'])
        self.assertFalse(result['behaviorVerified'])

    def test_cursor_and_scope(self):
        first = self.run_preview(page_size=1)
        second = self.run_preview(page_size=1, cursor=first['cursor'])
        self.assertNotEqual(first['queue'][0]['value'], second['queue'][0]['value'])
        with self.assertRaises(ValueError):
            self.run_preview(cursor=dict(first['cursor'], revision='old'))
        self.model.profile = 'other'
        self.assertEqual(self.run_preview()['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
