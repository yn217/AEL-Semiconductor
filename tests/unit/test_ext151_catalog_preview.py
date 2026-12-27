import importlib.util
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[2] / "tools" / "ext151_catalog_preview.py"
spec = importlib.util.spec_from_file_location("ext151_catalog_preview", path)
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


class CatalogPreviewFixtureTest(unittest.TestCase):
    def test_versions_and_missing_dependency(self):
        results = preview.run_fixture()
        self.assertEqual([r["release"] for r in results],
                         ["sync_fifo@1.0", "sync_fifo@2.0", "sync_fifo@3.0"])
        self.assertEqual([r["status"] for r in results],
                         ["incompatible", "compatible", "unknown"])
        self.assertEqual(results[0]["diagnostics"][0]["code"], "CAT-004")
        self.assertEqual(results[2]["diagnostics"][0]["code"], "CAT-001")
        self.assertEqual(preview.run_fixture(), results)


if __name__ == "__main__":
    unittest.main()
