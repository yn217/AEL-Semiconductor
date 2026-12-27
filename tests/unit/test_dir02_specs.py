"""DIR-02 compatibility and link rebasing checks."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.dir02_specs import check, indexes, project
from tools.dir02_contract_refs import build as contract_refs


class SpecificationMigrationTest(unittest.TestCase):
    def test_contract_citations_resolve_without_guessing(self):
        refs = contract_refs()["entries"]
        self.assertTrue(refs)
        for entry in refs:
            for ref in entry["references"]:
                for candidate in ref["candidates"]:
                    self.assertTrue((ROOT / candidate).is_file(), candidate)
                if ref["state"] in {"resolved", "reviewed"}:
                    self.assertEqual(len(ref["candidates"]), 1)
                if ref["state"] == "reviewed":
                    self.assertIn(ref["evidence"].lower(), (ROOT / entry["contract"]).read_text(encoding="utf8").lower())

    def test_links_rebase_and_round_trip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            moves = {"docs/a.md": "specifications/product/a.md", "docs/b.md": "specifications/architecture/b.md"}
            source = '[B](b.md#section) [guide](../guide.md) [local](#here)\n```\n[B](b.md)\n```\n'
            result = project(source, "docs/a.md", moves["docs/a.md"], moves, root)
            self.assertIn("[B](../architecture/b.md#section)", result)
            self.assertIn("[guide](../../guide.md)", result)
            self.assertIn("```\n[B](b.md)\n```", result)
            reverse = {v: k for k, v in moves.items()}
            self.assertEqual(project(result, moves["docs/a.md"], "docs/a.md", reverse, root), source)

    def test_missing_and_duplicate_mappings_are_reported(self):
        with TemporaryDirectory() as tmp:
            entry = dict(old_path="docs/a.md", new_path="specifications/product/a.md", category="product")
            self.assertTrue(check([entry, entry], Path(tmp)))
            self.assertIn("specifications/INDEX.md", indexes([entry]))


if __name__ == "__main__":
    unittest.main()
