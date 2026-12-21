import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "section_inventory", Path(__file__).resolve().parents[2] / "tools/spec_section_inventory.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SectionInventoryTests(unittest.TestCase):
    def test_review_digests_survive_git_line_ending_conversion(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder) / "docs"
            docs.mkdir()
            path = docs / "01-a.md"
            path.write_bytes("# 要求\r\n本文\r\n".encode())
            windows = module.inventory(folder)
            path.write_bytes("# 要求\n本文\n".encode())
            self.assertEqual(windows, module.inventory(folder))

    def test_partition_fences_and_duplicate_document_numbers(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder) / "docs"
            docs.mkdir()
            (docs / "01-a.md").write_bytes(b"intro\r\n# A\r\n```sv\r\n# fake\r\n```\r\n## B\r\nend")
            (docs / "01-b.md").write_text("# Other\n", encoding="utf8")
            result = module.inventory(folder)
            a, b = result["documents"]
            self.assertEqual([(s["startLine"], s["endLine"]) for s in a["sections"]],
                             [(1, 1), (2, 5), (6, 7)])
            self.assertNotEqual(a["sections"][0]["id"], b["sections"][0]["id"])
            self.assertIn(2, result["missingDocumentNumbers"])

    def test_review_requires_current_digests_and_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder) / "docs"
            docs.mkdir()
            path = docs / "01-a.md"
            path.write_text("# A\ntext\n", encoding="utf8")
            doc = module.inventory(folder)["documents"][0]
            section = doc["sections"][0]
            receipt = dict(sectionId=section["id"], documentDigest=doc["documentDigest"],
                           sectionDigest=section["sectionDigest"], state="reviewed",
                           reviewer="reviewer", evidenceRefs=["review-1"])
            self.assertEqual(module.inventory(folder, [receipt])["counts"], {"reviewed": 1})
            receipt["evidenceRefs"] = []
            self.assertEqual(module.inventory(folder, [receipt])["counts"], {"unresolved": 1})
            path.write_text("# A\nchanged\n", encoding="utf8")
            self.assertEqual(module.inventory(folder, [receipt])["counts"], {"stale": 1})
            with self.assertRaises(ValueError):
                module.inventory(folder, [receipt, receipt])
