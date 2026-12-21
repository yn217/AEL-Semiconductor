"""Production server must serve the viewer modules it ships."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


class StaticAssetsTests(unittest.TestCase):
    def test_viewer_modules_are_allowed(self):
        viewer = Path(serve.ROOT) / "viewer"
        modules = [path.name for path in viewer.iterdir() if path.suffix in {".js", ".mjs"}]
        self.assertTrue(modules)
        self.assertEqual([], sorted(name for name in modules if "/" + name not in serve.STATIC))

    def test_allowed_files_exist(self):
        viewer = Path(serve.ROOT) / "viewer"
        self.assertEqual([], sorted(path for path in serve.STATIC
                                    if path != "/" and not (viewer / path.lstrip("/")).is_file()))


if __name__ == "__main__":
    unittest.main()
