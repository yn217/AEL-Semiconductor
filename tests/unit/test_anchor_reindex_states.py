"""#58 / PRD-007: a project is re-loaded after the RTL moved. A unique match follows the lines, a duplicated anchor is ambiguous,
a deleted one is missing, an edited one is changed; in the last three the client record is flagged invalid (the viewer must not
jump to the old span it still carries), and an approval resting on the anchor needs review."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews
import serve

ANCHOR, LINK = "ANC-RTL-WR-ACCEPT", "TR-RTL-003-A"
TEXT = "assign wr_accept = rst_n && wr_en && !full;"


class Reindex(unittest.TestCase):
    def test_spec_duplicate_at_original_position_is_ambiguous(self):
        model = self.before
        anchor = 'ANC-SPEC-002'
        line = model.anchor_spans[anchor]['startLine']
        path = model.sources['ART-SPEC'].path
        lines = path.read_text(encoding='utf8').splitlines(keepends=True)
        lines.insert(line, lines[line - 1])
        path.write_text(''.join(lines), encoding='utf8', newline='')
        current = model_loader.load(self.root, previous=model)
        self.assertNotIn(anchor, current.resolved)
        self.assertIn(anchor, current.ambiguous_anchors)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(temp.name) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        self.rtl = self.root / "rtl" / "sync_fifo.sv"
        model = model_loader.load(self.root)
        state = reviews.describe(model, model.records[LINK])
        reviews.write(self.root, model, "/api/v1/reviews", dict(
            profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=LINK,
            targetDigest=state["targetDigest"], decision="approved", reason="fixture"))
        self.before = model_loader.load(self.root)
        self.assertEqual(reviews.describe(self.before, self.before.records[LINK])["reviewState"], "approved")
        self.line = self.before.anchor_spans[ANCHOR]["startLine"]
        self.lines = self.rtl.read_text(encoding="utf-8").split("\n")
        self.assertIn(TEXT, self.lines[self.line - 1])

    def reindex(self, lines):
        self.rtl.write_text("\n".join(lines), encoding="utf-8", newline="")
        return model_loader.load(self.root, previous=self.before)

    def client_anchor(self, model):
        return next(item for item in serve.display_records(model) if item["id"] == ANCHOR)

    def assert_stopped(self, model, reason):
        self.assertNotIn(ANCHOR, model.resolved)
        self.assertNotIn(ANCHOR, model.anchor_spans)
        self.assertIs(self.client_anchor(model)["valid"], False)                            # the viewer must not jump
        self.assertTrue(any(d["entityId"] == ANCHOR and d["message"].endswith("Unresolved anchor: " + reason)
                            for d in model.diagnostics), [d["message"] for d in model.diagnostics if d["entityId"] == ANCHOR])
        state = reviews.describe(model, model.records[LINK])
        self.assertEqual(state["reviewState"], "stale")
        self.assertFalse(state["canApprove"])

    def test_inserted_lines_move_the_anchor_to_the_new_position(self):
        model = self.reindex(self.lines[:self.line - 1] + ["  // one", "  // two"] + self.lines[self.line - 1:])
        self.assertIn(ANCHOR, model.resolved)
        self.assertNotIn(ANCHOR, model.ambiguous_anchors)
        self.assertEqual(model.anchor_spans[ANCHOR]["startLine"], self.line + 2)
        self.assertIn(TEXT, model.sources["ART-RTL"].path.read_text(encoding="utf-8").split("\n")[model.anchor_spans[ANCHOR]["startLine"] - 1])
        self.assertIs(self.client_anchor(model)["valid"], True)
        self.assertEqual(reviews.describe(model, model.records[LINK])["reviewState"], "approved")   # the same text moved: still approved

    def test_a_duplicated_anchor_is_ambiguous(self):
        model = self.reindex(self.lines[:self.line] + [self.lines[self.line - 1]] + self.lines[self.line:])
        self.assertIn(ANCHOR, model.ambiguous_anchors)
        self.assert_stopped(model, "ambiguous")

    def test_a_deleted_anchor_is_missing_not_ambiguous(self):
        model = self.reindex(self.lines[:self.line - 1] + self.lines[self.line:])
        self.assertNotIn(ANCHOR, model.ambiguous_anchors)
        self.assert_stopped(model, "missing")

    def test_an_edited_anchor_is_changed(self):
        edited = self.lines[self.line - 1].replace("!full", "full")
        model = self.reindex(self.lines[:self.line - 1] + [edited] + self.lines[self.line:])
        self.assert_stopped(model, "changed")

    def test_restart_after_move_and_reindent_follows_or_stops_never_jumps_wrong(self):
        moved = ["// a", "// b"] + self.lines[:self.line - 1] + ["      " + self.lines[self.line - 1].strip()] + self.lines[self.line:]
        self.rtl.write_text("\n".join(moved), encoding="utf-8", newline="")
        model = model_loader.load(self.root)                                               # fresh process: no previous model
        self.assertIn(ANCHOR, model.resolved)
        span = model.anchor_spans[ANCHOR]
        self.assertEqual(span["startLine"], self.line + 2)
        self.assertIn(TEXT, moved[span["startLine"] - 1])
        self.assertIs(self.client_anchor(model)["valid"], True)


if __name__ == "__main__":
    unittest.main()
