import unittest

from tools.readiness_anchor_drift import changed_regions, file_change


class ReadinessRegionTest(unittest.TestCase):
    def test_added_section_is_reported_without_changed_declarations(self):
        old = b"# Spec\n## REQ-001\nExisting rule\n"
        new = old + b"## Reset exception\nNew rule\n"
        regions = changed_regions(old, new)
        self.assertEqual(regions[0]["current"]["sections"], ["Reset exception"])
        self.assertEqual(regions[0]["baseline"]["lineCount"], 0)
        self.assertIn("regions", file_change("spec.md", old, new, False))

    def test_fenced_heading_does_not_change_context(self):
        old = b"# Spec\n```sv\n# example\nold\n```\n"
        new = old.replace(b"old", b"new")
        self.assertEqual(changed_regions(old, new)[0]["current"]["sections"], ["Spec"])

    def test_line_endings_do_not_create_review_regions(self):
        self.assertEqual(changed_regions(b"# Spec\r\nRule\r\n", b"# Spec\nRule\n"), [])
