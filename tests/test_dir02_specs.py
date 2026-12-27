"""DIR-02 compatibility and link rebasing checks."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.dir02_specs import check, indexes, project


class SpecificationMigrationTest(unittest.TestCase):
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
