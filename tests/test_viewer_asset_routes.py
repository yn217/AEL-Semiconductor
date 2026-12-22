"""Local viewer module dependencies must be available through the HTTP allowlist."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


class ViewerAssetRoutesTest(unittest.TestCase):
    def test_local_module_references_are_served(self):
        viewer = ROOT / "viewer"
        missing = []
        for source in viewer.iterdir():
            if source.suffix not in (".js", ".mjs"):
                continue
            for name in re.findall(r"['\"]\./([^'\"]+\.(?:mjs|js))['\"]", source.read_text(encoding="utf-8")):
                if not (viewer / name).is_file() or "/" + name not in serve.STATIC:
                    missing.append((source.name, name))
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
