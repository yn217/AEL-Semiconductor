"""#481 docs/76 acceptance (COMM-D01..D06, GUI-76-01..05).
Model-level checks run viewer/features/gap-review/review-comments.mjs through node with normal/fault pairs.
UI-level checks require a real drawer in the served viewer; they FAIL until it exists (not skipped)."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEWER = ROOT / "viewer"


def probe():
    r = subprocess.run(["node", str(ROOT / "tests" / "review_comments_acceptance_probe.mjs")],
                       capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def viewer_text():
    return "\n".join(p.read_text(encoding="utf-8", errors="replace")
                     for p in VIEWER.rglob("*") if p.suffix in (".js", ".mjs", ".html") and p.name != "review-comments.mjs")


class ModelAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = probe()

    def test_comm_d01_resolve_does_not_approve(self):
        o = self.o
        self.assertTrue(o["resolveOk"]); self.assertEqual(o["resolvedStatus"], "resolved")
        self.assertFalse({"approval", "approved", "verdict", "pass"} & set(o["resolvedKeys"]))
        self.assertFalse(o["resolvedPasses"])
        self.assertFalse(o["resolveNoReason"])  # fault: no reason
        self.assertFalse(o["resolveTwice"])  # fault: double resolve

    def test_comm_d02_conflict_keeps_input(self):
        o = self.o
        self.assertTrue(o["replyOk"]); self.assertEqual(o["replyRevision"], 4)
        self.assertEqual(o["c409"], {"status": 409, "draft": "my draft", "same": True, "comments": 1})

    def test_comm_d03_stale_anchor_not_relocated(self):
        o = self.o
        self.assertFalse(o["sameStale"])
        self.assertEqual(o["diff"], {"stale": True, "relocated": False, "anchors": ["ANC-1", "ANC-2"], "status": "stale", "passes": False})

    def test_comm_d04_reopen_keeps_history(self):
        o = self.o
        self.assertEqual(o["reopen"]["status"], "reopened")
        self.assertEqual(len(o["reopen"]["history"]), 2)
        self.assertEqual(o["reopen"]["comments"], ["C1", "C3"])
        self.assertFalse(o["reopenFromOpen"])  # fault: reopen of open thread

    def test_comm_d05_malicious_markdown_inert(self):
        o = self.o
        self.assertFalse(o["benignLive"]); self.assertIn("<strong>bold</strong>", o["benignHtml"])
        self.assertFalse(o["badLive"]); self.assertFalse(o["drawerLive"])

    def test_gui_76_01_stale_not_moved_not_pass(self):
        o = self.o
        self.assertFalse(o["diff"]["relocated"]); self.assertEqual(o["diff"]["anchors"], ["ANC-1", "ANC-2"])
        self.assertFalse(o["resolvedOldSnapshotPasses"])
        self.assertFalse(o["resolvedPasses"])


class UiAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run(['node', 'tests/review_comments_drawer_probe.mjs'], cwd=ROOT,
                           capture_output=True, text=True, encoding='utf-8', timeout=60)
        if p.returncode:
            raise AssertionError(p.stderr)
        cls.probe = json.loads(p.stdout)

    def test_comm_d06_drawer_keeps_compare_position(self):
        self.assertTrue(self.probe['position'])

    def test_gui_76_02_late_response_ignored(self):
        self.assertTrue(self.probe['lateDiscard'])
        self.assertTrue(self.probe['conflict'])

    def test_gui_76_03_bidirectional_navigation(self):
        self.assertTrue(self.probe['navigation'])

    def test_gui_76_04_viewport_theme_scale(self):
        self.assertTrue(browser_evidence())

    def test_gui_76_05_real_fixture_dom_evidence(self):
        self.assertTrue(browser_evidence())


_browser_result = None


def browser_evidence():
    global _browser_result
    if _browser_result is None:
        p = subprocess.run(['node', 'tests/workbench_review_comments_acceptance_browser.cjs'], cwd=ROOT,
                           capture_output=True, text=True, encoding='utf-8', timeout=600)
        _browser_result = (p.returncode == 0 and 'review comments browser acceptance: PASS' in p.stdout, p.stderr)
    if not _browser_result[0]:
        raise AssertionError(_browser_result[1] or 'Browser acceptance failed')
    return True


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-v"])
