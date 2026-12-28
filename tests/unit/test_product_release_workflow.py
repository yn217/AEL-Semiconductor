import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import product_release_workflow as workflow
from sael.core.product_integration_review import document_inventory
from sael.cli.main import parse


class ReleaseWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.model = SimpleNamespace(root=self.root, complete=True, snapshot_id="snap", profile="default")
        self.manifest = {"scope": {"snapshotId": "snap", "profileId": "default", "stage": "M2"},
                         "gates": [], "evidence": []}
        self.write_manifest()

    def write_manifest(self):
        (self.root / "release.json").write_text(json.dumps(self.manifest), encoding="utf8")

    def test_missing_evidence_and_explicit_record(self):
        result = workflow.assess(self.model, "release.json", history_name="history.jsonl")
        self.assertEqual(result["decision"]["decision"], "not_ready")
        self.assertTrue(result["gate"]["blockers"])
        self.assertFalse((self.root / "history.jsonl").exists())
        for _ in range(2):
            result = workflow.assess(self.model, "release.json", history_name="history.jsonl", record=True)
        self.assertEqual(len(result["history"]), 1)

    def test_identity_and_history_cannot_promote(self):
        self.manifest["scope"]["profileId"] = "other"
        self.write_manifest()
        (self.root / "history.jsonl").write_text(json.dumps(
            {"decision": "approved", "scopeDigest": "old", "gateDigest": "old"}) + "\n", encoding="utf8")
        result = workflow.assess(self.model, "release.json", history_name="history.jsonl")
        self.assertEqual(result["decision"]["decision"], "not_ready")
        self.assertIn("PROJECT_IDENTITY_UNVERIFIED", {b["code"] for b in result["gate"]["blockers"]})
        self.assertEqual(result["history"][0]["decision"], "approved")

    def test_path_and_cli_guards(self):
        with self.assertRaises(ValueError):
            workflow.assess(self.model, "../release.json")
        with self.assertRaises(ValueError):
            workflow.assess(self.model, "release.json", history_name="release.json", record=True)
        with self.assertRaises(ValueError):
            workflow.assess(self.model, "release.json", record=True)
        args = parse(["release-assess", "release.json", "--history", "history.jsonl", "--record"])
        self.assertEqual(args.command, "release-assess")
        self.assertTrue(args.record)

    def test_incomplete_history_is_preserved_and_refused(self):
        history = self.root / "history.jsonl"
        original = b'{"decision":"not_ready","scopeDigest":"S","gateDigest":"G"}'
        history.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "Incomplete release history"):
            workflow._append(history, dict(decision="not_ready", scopeDigest="S", gateDigest="G"))
        self.assertEqual(history.read_bytes(), original)

    def test_cross_review_inventory_requires_all_chapters(self):
        docs = self.root / "docs"
        docs.mkdir()
        for number in range(1, 100):
            (docs / f"{number:02d}-chapter.md").write_text("source", encoding="utf8")
        self.assertIsNone(document_inventory(self.root))
        (docs / "100-chapter.md").write_text("source", encoding="utf8")
        (docs / "34-extra.md").write_text("source", encoding="utf8")
        self.assertEqual(len(document_inventory(self.root)), 101)
