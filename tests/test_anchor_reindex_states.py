"""#58 / PRD-007: a project is re-loaded after the RTL moved. A unique match follows the lines, a duplicated anchor is ambiguous,
a deleted one is missing; in the last two no span is offered (no jump), and an approval resting on the anchor needs review."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews

ANCHOR, LINK = "ANC-RTL-WR-ACCEPT", "TR-RTL-003-A"
TEXT = "assign wr_accept = rst_n && wr_en && !full;"


class Reindex(unittest.TestCase):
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

    def test_inserted_lines_move_the_anchor_to_the_new_position(self):
        model = self.reindex(self.lines[:self.line - 1] + ["  // one", "  // two"] + self.lines[self.line - 1:])
        self.assertIn(ANCHOR, model.resolved)
        self.assertNotIn(ANCHOR, model.ambiguous_anchors)
        self.assertEqual(model.anchor_spans[ANCHOR]["startLine"], self.line + 2)
        self.assertIn(TEXT, model.sources["ART-RTL"].path.read_text(encoding="utf-8").split("\n")[model.anchor_spans[ANCHOR]["startLine"] - 1])

    def test_a_duplicated_anchor_is_ambiguous_and_offers_no_position(self):
        model = self.reindex(self.lines[:self.line] + [self.lines[self.line - 1]] + self.lines[self.line:])
        self.assertIn(ANCHOR, model.ambiguous_anchors)
        self.assertNotIn(ANCHOR, model.resolved)
        self.assertNotIn(ANCHOR, model.anchor_spans)
        self.assertNotEqual(reviews.describe(model, model.records[LINK])["reviewState"], "approved")

    def test_a_deleted_anchor_is_missing_not_ambiguous_and_offers_no_position(self):
        model = self.reindex(self.lines[:self.line - 1] + self.lines[self.line:])
        self.assertNotIn(ANCHOR, model.resolved)
        self.assertNotIn(ANCHOR, model.ambiguous_anchors)
        self.assertNotIn(ANCHOR, model.anchor_spans)
        state = reviews.describe(model, model.records[LINK])
        self.assertEqual(state["reviewState"], "stale")
        self.assertFalse(state["canApprove"])


if __name__ == "__main__":
    unittest.main()
