from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import artifact_refresh
import model_loader


class ArtifactRefreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'project'
        shutil.copytree(ROOT / 'examples/sync_fifo', self.root)
        self.source = self.root / 'rtl/sync_fifo.sv'
        with self.source.open('ab') as stream:
            stream.write(b'\n// source revision\n')
        self.model = model_loader.load(self.root, verify=True)

    def test_reviewed_update_preserves_source_and_invalidates_old_ranges(self):
        original = self.source.read_bytes()
        plan, _ = artifact_refresh.plan(self.model, 'ART-RTL', 'Review source revision')
        result = artifact_refresh.apply(self.model, 'ART-RTL', 'Review source revision', plan['planDigest'])
        record = json.loads((self.root / plan['sidecar']).read_text(encoding='utf8'))
        self.assertEqual(record['revision'], plan['oldRevision'] + 1)
        self.assertEqual(record['contentHash'], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.source.read_bytes(), original)
        self.assertTrue(Path(result['audit']).is_file())
        current = model_loader.load(self.root, verify=True)
        self.assertNotIn('ART-RTL', current.stale)
        self.assertTrue(any(a.get('artifact') == 'ART-RTL' and aid not in current.resolved
                            for aid, a in current.records.items() if a['kind'] == 'Anchor'))

    def test_changed_source_rejects_old_plan(self):
        plan, _ = artifact_refresh.plan(self.model, 'ART-RTL', 'Review')
        with self.source.open('ab') as stream:
            stream.write(b'// another revision\n')
        with self.assertRaisesRegex(ValueError, 'plan changed'):
            artifact_refresh.apply(self.model, 'ART-RTL', 'Review', plan['planDigest'])

    def test_reason_and_stale_artifact_required(self):
        with self.assertRaises(ValueError):
            artifact_refresh.plan(self.model, 'ART-RTL', '')
        with self.assertRaises(ValueError):
            artifact_refresh.plan(self.model, 'ART-SPEC', 'Review')


if __name__ == '__main__':
    unittest.main()
