import unittest

from tools.readiness_anchor_drift import changed_regions, file_change, unmapped_declarations


class ReadinessRegionTest(unittest.TestCase):
    def test_unmapped_new_declarations_are_reported_by_group(self):
        current = dict(requirements={"PRD-001": {"source": {"line": 1}},
                                     "PRD-002": {"source": {"line": 2}}},
                       acceptance={}, devTasks={"DEV-001": {"source": {"line": 3}}})
        matrix = dict(requirements=[{"id": "PRD-001"}], acceptance=[], devTasks=[])
        self.assertEqual(unmapped_declarations(current, matrix), [
            dict(group="requirements", id="PRD-002", source={"line": 2}),
            dict(group="devTasks", id="DEV-001", source={"line": 3})])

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
