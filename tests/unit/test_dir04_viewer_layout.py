import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('dir04', ROOT / 'tools/dir04_viewer_layout.py')
dir04 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dir04)


class ViewerLayout(unittest.TestCase):
    def test_literal_import_must_resolve_to_a_served_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'app').mkdir()
            (root / 'app/a.mjs').write_text("import './missing.mjs'\n", encoding='utf-8')
            canonical = {'/app/a.mjs'}
            resolve = lambda url: url[1:] if url in canonical else None
            _, errors = dir04.inspect(root, canonical, set(), {}, resolve)
            self.assertIn('broken import: app/a.mjs -> /app/missing.mjs', errors)
            (root / 'app/missing.mjs').write_text('export const value=1', encoding='utf-8')
            canonical.add('/app/missing.mjs')
            self.assertEqual(dir04.inspect(root, canonical, set(), {}, resolve)[1], [])

    def test_checked_in_layout_is_served(self):
        ledger, errors = dir04.inspect()
        self.assertEqual(errors, [])
        self.assertIn('/eda-adapter.mjs', ledger['legacyAliases'])
