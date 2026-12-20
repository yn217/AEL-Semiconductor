"""Every module the viewer imports must be served, or the whole page silently fails to load (404 on import)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

IMPORT = re.compile(r"""(?:^|[\s;])(?:import|export)\b[^'"\n;]*?\bfrom\s*['"](\./[^'"]+)['"]|import\(\s*['"](\./[^'"]+)['"]\s*\)""", re.M)


class ViewerStaticImports(unittest.TestCase):
    def test_all_bundled_viewer_modules_are_served(self):
        missing = [path.name for path in (ROOT / 'viewer').iterdir()
                   if path.is_file() and path.suffix in ('.js', '.mjs', '.css')
                   and '/' + path.name not in serve.STATIC]
        self.assertEqual(sorted(missing), [])

    def test_every_relative_import_of_a_served_module_is_served(self):
        missing = []
        for path in sorted((ROOT / 'viewer').glob('*')):
            if path.suffix not in ('.js', '.mjs') or '/' + path.name not in serve.STATIC:
                continue
            for match in IMPORT.finditer(path.read_text(encoding='utf8')):
                target = match.group(1) or match.group(2)
                if '/' + target[2:] not in serve.STATIC:
                    missing.append(f'{path.name} imports {target}')
        self.assertEqual(missing, [])

    def test_every_served_viewer_file_exists(self):
        absent = [name for name in serve.STATIC
                  if name.endswith(('.js', '.mjs', '.css')) and not (ROOT / 'viewer' / name[1:]).exists()]
        self.assertEqual(absent, [])


if __name__ == '__main__':
    unittest.main()
