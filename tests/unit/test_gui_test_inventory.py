import tempfile
from pathlib import Path
import unittest

from tools.gui_test_inventory import inventory
from sael.core.gui_acceptance_gate import detect_test_relaxation, valid_test_inventory


class TestInventoryTest(unittest.TestCase):
    def test_gate_rejects_placeholder_inventory(self):
        self.assertFalse(valid_test_inventory({"before": {"T": {}}, "after": {"T": {}}}))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_example.py"
            path.write_text("def test_value(): assert x == 3\n", encoding="utf-8")
            captured = inventory([path.name], directory)
            self.assertTrue(valid_test_inventory({"before": captured, "after": captured}))
            next(iter(captured.values()))["assertionDigest"] = "invalid"
            self.assertFalse(valid_test_inventory({"before": captured, "after": captured}))

    def test_assertion_and_skip_changes_are_visible(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_example.py"
            path.write_text("def test_value():\n    assert value == 3\n", encoding="utf-8")
            before = inventory([path.name], directory)
            path.write_text("@pytest.mark.skip\ndef test_value():\n    assert value == 4\n", encoding="utf-8")
            after = inventory([path.name], directory)
            changes = detect_test_relaxation(before, after)
            self.assertTrue(any("skip added" in x for x in changes))
            self.assertTrue(any("assertionDigest changed" in x for x in changes))

    def test_javascript_changes_and_skip_require_review(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.test.mjs"
            path.write_text("test('x', () => assert.equal(x, 3))", encoding="utf-8")
            before = inventory([path.name], directory)
            path.write_text("test.skip('x', () => assert.equal(x, 4))", encoding="utf-8")
            changes = detect_test_relaxation(before, inventory([path.name], directory))
            self.assertTrue(any("skip added" in x for x in changes))
            self.assertTrue(any("sourceDigest changed" in x for x in changes))

    def test_helper_changes_are_bound_to_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_example.py"
            path.write_text("def expected(): return 3\ndef test_value(): assert x == expected()\n", encoding="utf-8")
            before = inventory([path.name], directory)
            path.write_text("def expected(): return 4\ndef test_value(): assert x == expected()\n", encoding="utf-8")
            changes = detect_test_relaxation(before, inventory([path.name], directory))
            self.assertTrue(any("helperDigest changed" in x for x in changes))
