"""Every module the viewer imports must be served, or the whole page silently fails to load (404 on import)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve

IMPORT = re.compile(r"""(?:^|[\s;])(?:import|export)\b[^'"\n;]*?\bfrom\s*['"](\.\.?/[^'"]+)['"]|import\(\s*['"](\.\.?/[^'"]+)['"]\s*\)""", re.M)


class ViewerStaticImports(unittest.TestCase):
    def test_all_bundled_viewer_modules_are_served(self):
        viewer = ROOT / 'viewer'
        missing = [path.relative_to(viewer).as_posix() for path in viewer.rglob('*')
                   if path.is_file() and path.suffix in ('.js', '.mjs', '.css')
                   and '/' + path.relative_to(viewer).as_posix() not in serve.STATIC]
        self.assertEqual(sorted(missing), [])

    def test_all_viewer_assets_are_in_source_distribution(self):
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        included = {line.split(maxsplit=1)[1] for line in manifest.splitlines() if line.startswith("include viewer/")}
        assets = {path.relative_to(ROOT).as_posix() for path in (ROOT / "viewer").rglob("*")
                  if path.is_file() and path.suffix in (".js", ".mjs", ".css")}
        self.assertEqual(sorted(assets - included), [])

    def test_every_relative_import_of_a_served_module_is_served(self):
        missing = []
        viewer = (ROOT / 'viewer').resolve()
        for path in sorted(viewer.rglob('*')):
            if path.suffix not in ('.js', '.mjs') or '/' + path.relative_to(viewer).as_posix() not in serve.STATIC:
                continue
            for match in IMPORT.finditer(path.read_text(encoding='utf8')):
                target = match.group(1) or match.group(2)
                resolved = (path.parent / target).resolve()
                if not resolved.is_file() or '/' + resolved.relative_to(viewer).as_posix() not in serve.STATIC:
                    missing.append(f'{path.name} imports {target}')
        self.assertEqual(missing, [])

    def test_every_served_viewer_file_exists(self):
        absent = [name for name in serve.STATIC
                  if name.endswith(('.js', '.mjs', '.css')) and not (ROOT / 'viewer' / serve.resolve_static(name)).exists()]
        self.assertEqual(absent, [])

    def test_legacy_flat_urls_still_resolve(self):
        for name in ('/app.js', '/style.css', '/graph.js', '/highlight-worker.js', '/bootstrap.js', '/'):
            self.assertTrue((ROOT / 'viewer' / serve.resolve_static(name)).is_file(), name)


if __name__ == '__main__':
    unittest.main()
