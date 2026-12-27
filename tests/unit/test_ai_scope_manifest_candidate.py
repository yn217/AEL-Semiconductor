from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from candidates.ai_scope_manifest import scope_manifest


class ScopeManifestTest(unittest.TestCase):
    def test_only_explicit_inputs_are_hashed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("rtl.sv", "spec.md", "other.txt"):
                (root / name).write_text(name, encoding="utf8")
            m = scope_manifest(root, ["rtl.sv"], ["spec.md"], ["other.txt"])
            self.assertEqual(set(m["inputDigests"]), {"rtl.sv", "spec.md"})
            with self.assertRaises(ValueError):
                scope_manifest(root, ["rtl.sv"], ["other.txt"], ["other.txt"])
            with self.assertRaises(ValueError):
                scope_manifest(root, ["../escape"], [], [])
