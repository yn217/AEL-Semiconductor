import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_md_links  # noqa: E402


class CheckMdLinks(unittest.TestCase):
    def test_valid_and_external_links_pass(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "b.md").write_text("x", encoding="utf-8")
            (root / "a.md").write_text(
                "[b](b.md#sec) [w](https://example.com) [s](#top)\n", encoding="utf-8")
            self.assertEqual(check_md_links.check([str(root)]), [])

    def test_broken_link_detected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "a.md").write_text("[b](missing.md)\n", encoding="utf-8")
            errs = check_md_links.check([str(root)])
            self.assertEqual(len(errs), 1)
            self.assertIn("missing.md", errs[0])

    def test_fenced_code_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "a.md").write_text("```\n[b](missing.md)\n```\n", encoding="utf-8")
            self.assertEqual(check_md_links.check([str(root)]), [])


if __name__ == "__main__":
    unittest.main()
