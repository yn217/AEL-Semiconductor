"""PRD-003: many-to-many link reconciliation over the real sync_fifo project."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import link_reconciliation
import model_loader

FIFO = ROOT / "examples/sync_fifo"


def project_copy(tmp):
    return shutil.copytree(FIFO, Path(tmp) / "p", ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))


def expected_counts():
    """Independent count straight from the trace JSON files."""
    traces = [json.loads(p.read_text("utf8")) for p in (FIFO / ".sael/traces").glob("*.json")]
    req = {t["from"]["id"] for t in traces if t["relation"] == "verified_by"}
    patterns = {t["to"]["id"] for t in traces if t["relation"] == "verified_by"}
    sva = {(r, t["id"]) for t in traces if t["relation"] == "observed_by" and t["to"]["id"] == "ART-SVA"
           for r in {v["from"]["id"] for v in traces if v["relation"] == "verified_by" and v["to"]["id"] == t["from"]["id"]}}
    return req, patterns, sva


class ReconcileTest(unittest.TestCase):
    def test_counts_and_reverse_match_records(self):
        model = model_loader.load(FIFO)
        report = link_reconciliation.reconcile(model)
        self.assertTrue(report["consistent"], report["problems"])
        self.assertEqual(report["forward"], report["reverse"])
        req, patterns, sva = expected_counts()
        self.assertEqual(report["distinctTargets"]["pattern"], len(patterns))
        self.assertEqual(report["counts"]["sva"], len(sva))
        self.assertEqual(report["distinctTargets"]["sva"], 1)
        self.assertEqual(report["distinctTargets"]["rtl"], 1)
        self.assertEqual(report["distinctTargets"]["spec"], 1)
        self.assertEqual({r for r, _ in sva}, set(report["reverseOf"]["ART-SVA|sva"]))
        self.assertEqual(report["distinctTargets"]["coverage"], 0)
        self.assertEqual(report["counts"]["result"], 0)
        self.assertIn("ART-SVA", report["manyToMany"]["targetsWithMultipleRequirements"])
        self.assertTrue(report["manyToMany"]["requirementsWithMultipleTargets"])

    def test_removed_anchor_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            (root / ".sael/anchors/ANC-SVA-A-FULL-REJECT.json").unlink()
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertFalse(report["consistent"])
            self.assertTrue(report["problems"])

    def test_removed_trace_drops_count(self):
        base = link_reconciliation.reconcile(model_loader.load(FIFO))
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            (root / ".sael/traces/TR-RTL-003-A.json").unlink()
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertEqual(report["counts"]["rtl"], base["counts"]["rtl"] - 1)


if __name__ == "__main__":
    unittest.main()
