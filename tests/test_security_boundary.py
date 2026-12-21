"""AT-020: local path policy and source-preserving Markdown safety."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model_loader import safe_path


class SecurityBoundaryTest(unittest.TestCase):
    def test_rejects_foreign_and_parent_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            self.assertEqual(safe_path(root, 'specs/fifo.md'), root / 'specs/fifo.md')
            for name in ('../secret', r'..\secret', '/etc/passwd', r'C:\secret',
                         r'\\server\share\secret', 'file:stream', 'nul', 'bad\0name'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    safe_path(root, name)

    def test_rejects_link_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            with tempfile.TemporaryDirectory() as outside:
                try:
                    (root / 'escape').symlink_to(outside, target_is_directory=True)
                except OSError as exc:
                    self.skipTest('Symlink creation unavailable: ' + str(exc))
                with self.assertRaises(ValueError):
                    safe_path(root, 'escape/secret.md')

    def test_markdown_payloads_are_inert(self):
        node = shutil.which('node')
        self.assertIsNotNone(node, 'Node is required to verify the browser renderer')
        subprocess.run([node, str(ROOT / 'tests/markdown_security.mjs')], cwd=ROOT, check=True)


if __name__ == '__main__':
    unittest.main()
