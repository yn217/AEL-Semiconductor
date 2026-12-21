import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.readiness_anchor_drift import classify, file_change, git_blob


class AnchorDriftTests(unittest.TestCase):
    def test_classification_preserves_changed_text(self):
        old = dict(source=dict(path="a.md", line=2), text="PRD-001 original")
        moved = dict(source=dict(path="a.md", line=5), text=old["text"])
        changed = dict(moved, text="PRD-001 changed")
        self.assertEqual(classify(old, old), "unchanged")
        self.assertEqual(classify(old, moved), "moved")
        self.assertEqual(classify(old, changed), "declaration_changed")
        self.assertEqual(classify(None, moved), "baseline_unavailable")
        self.assertEqual(classify(old, None), "missing_declaration")

    def test_git_text_hash(self):
        self.assertEqual(git_blob(b"one\r\ntwo\r\n"), git_blob(b"one\ntwo\n"))

    def test_diff_ignores_checkout_line_endings(self):
        result = file_change("a.md", b"one\ntwo\n", b"one\r\nthree\r\n", True)
        self.assertIn("-two\n+three\n", result["diff"])
        self.assertNotIn("-one", result["diff"])
        self.assertEqual(file_change("a.md", b"one\n", b"one\r\n", True)["diff"], "")
