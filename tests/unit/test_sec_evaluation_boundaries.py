import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluation_workbench as ev
import golden_workbench as golden
import mutation_workbench as mutation


class EvaluationBoundaryTests(unittest.TestCase):
    def test_individual_golden_decisions_flow_into_mutation_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def call(op, actor="author", **payload):
                return golden.action(root, op, actor, "review", payload)

            ident = call("golden-generate")["draftId"]
            body = golden.generate(root)
            annotation = {c["caseId"]: [o["statement"] for o in c["objects"]
                if o["kind"] == "ATOMIC_REQUIREMENT"] for c in body["cases"]}
            cid = body["cases"][0]["caseId"]
            annotation[cid][0] = "独立抽出で訂正した要求"
            call("golden-blind-package", "annotator", draftId=ident)
            preview = call("golden-annotation-preview", "annotator", draftId=ident, annotation=annotation)
            call("golden-annotation", "annotator", draftId=ident, annotation=annotation,
                 previewDigest=preview["previewDigest"])
            items = call("golden-review-preview", "reviewer", draftId=ident)["differenceItems"]
            self.assertEqual(len(items), 2)
            decisions = {i["id"]: dict(decision="ACCEPT_ANNOTATION", evidence=["line:3"]) for i in items}
            preview = call("golden-review-preview", "reviewer", draftId=ident, decisions=decisions)
            call("golden-review", "reviewer", draftId=ident, decisions=decisions,
                 previewDigest=preview["previewDigest"])
            exported = call("golden-export", draftId=ident)["dataset"]
            case, _ = mutation.source(root, ident, cid)
            self.assertIn("独立抽出で訂正した要求", [o.get("statement") for o in case["objects"]])
            self.assertIn("独立抽出で訂正した要求", [a["features"]["statement"] for a in exported["atoms"]])

    def test_holdout_requires_private_path_and_admin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = dict(id="d", seriesId="s", path="public.md", sha256=hashlib.sha256(b"source").hexdigest())
            body = dict(revision="r", partition="HOLDOUT", documents=[doc], atoms=[])
            with self.assertRaises(PermissionError):
                ev.dataset_body(root, body)
            config = root / ".sael/coverage/golden-access.json"
            config.parent.mkdir(parents=True)
            config.write_text('{"datasetAdmins":["admin"]}', encoding="utf8")
            with patch("getpass.getuser", return_value="admin"):
                with self.assertRaises(ValueError):
                    ev.dataset_body(root, body)

    def test_partition_rejects_same_hash_under_different_series(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = ev.db_open(Path(tmp))
            try:
                body = dict(partition="DEV", documents=[dict(seriesId="a", sha256="same")])
                ident = ev.put(db, "dataset", body, "author", "test")
                db.execute("UPDATE objects SET reviewer='reviewer' WHERE id=?", (ident,))
                with self.assertRaises(ValueError):
                    ev.check_partition(db, dict(partition="TUNE", documents=[dict(seriesId="b", sha256="same")]))
            finally:
                db.close()
