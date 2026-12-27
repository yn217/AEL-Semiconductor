from pathlib import Path
import json
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import decision_rule_review as reviews
from combination_preview import decision_page


class DecisionRuleReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "analysis").mkdir()
        self.file = root / "analysis/decision-table-preview.json"
        shutil.copyfile(ROOT / "examples/sync_fifo/analysis/decision-table-preview.json", self.file)
        table = json.loads(self.file.read_text("utf8"))
        anchors = {a for rule in table["rules"] for value in rule["expectations"].values()
                   for a in value["sourceAnchorRefs"]}
        self.model = SimpleNamespace(root=root, profile="default", snapshot_id="snap",
            resolved=anchors, records={a: dict(kind="Anchor", artifact="SPEC") for a in anchors},
            anchor_spans={a: dict(startLine=1, startColumn=1, endLine=1, endColumn=2) for a in anchors})
        self.model.records["SPEC"] = dict(kind="Artifact", artifactKind="spec")
        self.model.records["RTL"] = dict(kind="Artifact", artifactKind="rtl")
        self.rule = table["rules"][0]["id"]

    def body(self):
        ctx = reviews.view(self.model, 0, self.rule)
        return dict(snapshotId="snap", previewDigest=ctx["previewDigest"], draftRevision=0,
                    ruleId=self.rule, revision=0, decision="approved", reviewer="engineer",
                    reason="原文と期待を照合")

    def test_review_changes_only_matching_preview_and_snapshot(self):
        with patch("combination_preview.related_links", return_value={}):
            before = decision_page(self.model, 0, 1)
            self.assertEqual(before["rows"][0]["cells"][0]["specificationState"], "needs_review")
            body = self.body()
            reviews.submit(self.model, body)
            after = decision_page(self.model, 0, 1)
            self.assertEqual(after["rows"][0]["cells"][0]["specificationState"], "defined")
            self.assertNotEqual(before["reviewDigest"], after["reviewDigest"])
            with self.assertRaises(reviews.RuleReviewConflict):
                reviews.submit(self.model, body)
            self.model.snapshot_id = "new"
            self.assertEqual(decision_page(self.model, 0, 1)["rows"][0]["cells"][0]["specificationState"],
                             "needs_review")

    def test_changed_input_and_unresolved_anchors_cannot_be_approved(self):
        body = self.body()
        self.file.write_bytes(self.file.read_bytes() + b"\n")
        with self.assertRaises(reviews.RuleReviewConflict):
            reviews.submit(self.model, body)
        body = self.body()
        self.model.resolved.clear()
        with self.assertRaises(ValueError):
            reviews.submit(self.model, body)

    def test_rtl_only_basis_cannot_approve_rule_or_expectation(self):
        for record in self.model.records.values():
            if record.get("kind") == "Anchor":
                record["artifact"] = "RTL"
        with self.assertRaisesRegex(ValueError, "Specification basis"):
            reviews.submit(self.model, self.body())
        self.assertFalse(reviews.path(self.model.root).exists())

    def test_excerpts_are_optional_and_source_failures_remain_visible(self):
        source = SimpleNamespace(range_text=lambda *args: '原文')
        self.model.sources = {'SPEC': source}
        self.assertTrue(all('excerpt' not in a for a in reviews.view(self.model, 0, self.rule)['anchors'].values()))
        anchors = reviews.view(self.model, 0, self.rule, excerpts=True)['anchors']
        self.assertTrue(anchors)
        self.assertTrue(all(a['excerpt'] == '原文' for a in anchors.values()))
        self.model.sources.clear()
        anchors = reviews.view(self.model, 0, self.rule, excerpts=True)['anchors']
        self.assertTrue(all(a['excerptUnavailable'] for a in anchors.values()))
