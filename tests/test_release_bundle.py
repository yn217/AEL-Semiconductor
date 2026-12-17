import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_bundle


class ReleaseBundleTest(unittest.TestCase):
    def test_wheel_metadata_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo-1.0-py3-none-any.whl"
            with ZipFile(path, "w") as wheel:
                wheel.writestr("demo-1.0.dist-info/METADATA",
                               "Name: demo\nVersion: 1.0\nLicense-Expression: MIT\n")
            info = release_bundle.wheel_info(path)
            self.assertEqual((info["name"], info["version"], info["license"]), ("demo", "1.0", "MIT"))
            self.assertEqual(info["sha256"], release_bundle.digest(path))

    def test_manifest_detects_changes_missing_and_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.py"
            source.write_text("original", encoding="utf8")
            (root / "manifest.json").write_text(json.dumps({"source.py": release_bundle.digest(source)}),
                                                encoding="utf8")
            release_bundle.verify(root)
            source.write_text("changed", encoding="utf8")
            with self.assertRaises(ValueError):
                release_bundle.verify(root)
            source.unlink()
            with self.assertRaises(ValueError):
                release_bundle.verify(root)
            source.write_text("original", encoding="utf8")
            (root / "extra").write_text("extra", encoding="utf8")
            with self.assertRaises(ValueError):
                release_bundle.verify(root)

    def test_rejects_output_inside_source_tree(self):
        with self.assertRaises(ValueError):
            release_bundle.build(Path("unused"), release_bundle.ROOT / "docs" / "bundle")
