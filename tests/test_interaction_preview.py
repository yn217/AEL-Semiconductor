from pathlib import Path
import json
import os
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from interaction_preview import interaction_page


class InteractionPreviewTest(unittest.TestCase):
    def setUp(self):
        self.model = SimpleNamespace(root=ROOT / 'examples/sync_fifo', profile='default',
                                     snapshot_id='S', records={})

    def test_preview_reuses_version_and_reloads_replaced_file(self):
        raw = (self.model.root / 'analysis/interaction-preview.json').read_bytes()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            path = root / 'analysis/interaction-preview.json'
            path.write_bytes(raw)
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            first = interaction_page(model)
            with patch.object(Path, 'open', side_effect=AssertionError('unexpected reread')):
                self.assertEqual(interaction_page(model)['previewDigest'], first['previewDigest'])
            data = json.loads(raw)
            data['title'] += ' updated'
            replacement = path.with_suffix('.tmp')
            replacement.write_text(json.dumps(data), encoding='utf8')
            os.replace(replacement, path)
            second = interaction_page(model)
            self.assertNotEqual(first['previewDigest'], second['previewDigest'])
            self.assertEqual(second['title'], data['title'])

    def test_symmetric_and_directional_pairs(self):
        a = interaction_page(self.model, matrix=(0, 0, 'same_edge'), size=12)
        counts = {(c['left'], c['right']): c['count'] for c in a['cells']}
        self.assertEqual(counts[('READ', 'WRITE')], 4)
        self.assertEqual(counts[('WRITE', 'READ')], 4)
        b = interaction_page(self.model, matrix=(0, 0, 'before'), size=12)
        counts = {(c['left'], c['right']): c['count'] for c in b['cells']}
        self.assertEqual(counts[('READ', 'WRITE')], 2)
        self.assertEqual(counts[('WRITE', 'READ')], 1)
        self.assertEqual(counts[('WRITE', 'WRITE')], 1)
        reverse = interaction_page(self.model, pair=('before', 'WRITE', 'READ'))
        self.assertEqual(reverse['total'], 1)
        self.assertEqual(reverse['cases'][0]['id'], 'OPC-FIFO-04')
        pair = interaction_page(self.model, pair=('same_edge', 'WRITE', 'READ'), size=1)
        self.assertEqual(pair['total'], 4)
        self.assertEqual(pair['next'], 1)

    def test_timeline_windows_keep_observation_phase_and_provenance(self):
        first = interaction_page(self.model, case_id='OPC-FIFO-02', size=1)
        self.assertEqual(first['nextStep'], 1)
        self.assertEqual(first['case']['expectations'][0]['phase'], 'post')
        self.assertEqual(first['case']['expectations'][0]['value'], '7')
        last = interaction_page(self.model, case_id='OPC-FIFO-02', start=1, size=1)
        self.assertIsNone(last['nextStep'])
        self.assertEqual(last['case']['steps'][0]['edge'], 1)
        self.assertEqual(first['previewDigest'], last['previewDigest'])
        self.assertFalse(last['behaviorVerified'])
        self.assertTrue(last['case']['expectations'][0]['sourceAnchorRefs'])
        relation = first['case']['relations'][0]
        self.assertEqual(relation['kind'], 'before')
        self.assertEqual(first['case']['relatedOccurrences'][relation['to']]['edge'], 1)
        self.assertEqual(first['case']['relatedOccurrences'][relation['to']]['stepIndex'], 1)
        self.assertEqual(last['case']['relations'][0], relation)

    def test_invalid_profile_and_window(self):
        self.model.profile = 'other'
        with self.assertRaises(ValueError):
            interaction_page(self.model)
        self.model.profile = 'default'
        with self.assertRaises(ValueError):
            interaction_page(self.model, size=51, matrix=(0, 0, 'same_edge'))
        with self.assertRaises(KeyError):
            interaction_page(self.model, case_id='UNKNOWN')

    def test_isolated_missing_and_conflicting_expectations_are_reported(self):
        data = json.loads((self.model.root / 'analysis/interaction-preview.json').read_text(encoding='utf8'))
        case = data['cases'][0]
        case['expectations'].append(dict(case['expectations'][0], id='E9', value='1', sourceAnchorRefs=[]))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'analysis').mkdir()
            (root / 'analysis/interaction-preview.json').write_text(json.dumps(data), encoding='utf8')
            model = SimpleNamespace(root=root, profile='default', snapshot_id='S', records={})
            page = interaction_page(model, case_id=case['id'])
        self.assertIn(dict(code='missing_basis', expectationIds=['E9']), page['diagnostics'])
        self.assertIn(dict(code='conflicting_literals', expectationIds=['E0', 'E9']), page['diagnostics'])
        self.assertFalse(page['behaviorVerified'])


if __name__ == '__main__':
    unittest.main()
