import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import document_structure
import model_loader
from source_anchor_bridge import IntervalIndex, commit, preview, resolve_range, resolve_ranges, source_line_starts
from source_identity import Conflict, SourceLedger, manifest_digest
from source_identity_import import structure_elements


class AnchorBridgeTests(unittest.TestCase):
    def test_source_coordinates_use_lf_and_preserve_unicode_separators(self):
        raw = '先頭\u2028😀\r\n次行\n'
        self.assertEqual(source_line_starts(raw), [0, 6, 9])

    def test_interval_index(self):
        index = IntervalIndex([(0, 100, "root"), (5, 20, "section"), (8, 12, "cell"), (22, 30, "other")])
        self.assertEqual({x[2] for x in index.containing(9, 11)}, {"root", "section", "cell"})
        self.assertEqual({x[2] for x in index.containing(19, 23)}, {"root"})

    def test_real_fifo_anchors(self):
        root = Path(__file__).resolve().parents[2] / "examples/sync_fifo"
        source = root / "specs/fifo.md"
        manifest = document_structure.decompose(source, document_id="DOC-FIFO", revision_id="REV-1")
        elements = structure_elements(manifest)
        revision = ("REV-1", manifest_digest(elements))
        model = model_loader.load(root, verify=True)
        with tempfile.TemporaryDirectory() as tmp:
            ledger = SourceLedger(Path(tmp) / "ledger.db")
            try:
                plan = ledger.preview("DOC-FIFO", revision, elements, manifest["source"]["hash"])
                ledger.commit(plan, elements, lambda: manifest["source"]["hash"])
                results = preview(model, ledger, manifest, source)
                ready = [r for r in results if r["status"] == "READY"]
                self.assertTrue(ready, results)
                commit(ledger, results, source, manifest["source"]["hash"])
                commit(ledger, results, source, manifest["source"]["hash"])
                original_open = Path.open
                with patch.object(Path, "open", autospec=True, side_effect=original_open) as opened:
                    batch = resolve_ranges(ledger, [r["anchorId"] for r in ready], source, revision,
                                           origin_revision=revision)
                self.assertEqual(opened.call_count, 1)
                self.assertEqual([r["span"] for r in batch], [r["span"] for r in ready])
                for r in ready:
                    resolved = resolve_range(ledger, r["anchorId"], source, revision, origin_revision=revision)
                    self.assertEqual(resolved["rangeStatus"], "VERIFIED")
                    self.assertEqual(resolved["span"], r["span"])
                altered = Path(tmp) / "changed.md"
                altered.write_text("changed", encoding="utf8")
                self.assertEqual(resolve_range(ledger, ready[0]["anchorId"], altered, revision)["rangeStatus"],
                                 "SOURCE_MISMATCH")
                altered.write_bytes(b'\xff')
                self.assertEqual(resolve_range(ledger, ready[0]["anchorId"], altered, revision)["rangeStatus"],
                                 "SOURCE_MISMATCH")
                with self.assertRaises(Conflict):
                    commit(ledger, results, altered, manifest["source"]["hash"])
            finally:
                ledger.close()
