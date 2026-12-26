import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import coverage_workbench as coverage
import human_review_store as reviews
from reference_workbench import scope_binding


class HumanReviewStoreTest(unittest.TestCase):
    def test_preview_commit_roles_and_replay(self):
        scope = dict(coverageScopeId="s", snapshotId="snap", profileId="p", generation=1,
                     documents=[dict(sourceId="doc")])
        binding = scope_binding(scope)
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / ".sael"
            (folder / "coverage").mkdir(parents=True)
            (folder / "human-review-policy.json").write_text(json.dumps(dict(revision="1",
                actors={"alice": ["OWNER"], "bob": ["OWNER"]}, targetAuthors={"T": "author"},
                families={"COV-004": dict(kind="REV-H002", roles=["OWNER"], evidence=["SOURCE_REFS"],
                                         decisions=2)})), encoding="utf-8")
            db = coverage.open_db(root)
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "m", "COV-004", "PROCESSED", "{}", "token", "FIXED", "PUBLISHED",
                        1, "1", "[]", "{}", 1))
            db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "m", "T", 0, 1, 1, 0, 0, 0, 0, '["ref"]', "{}", 0, 0))
            db.close()
            with patch.object(reviews.dashboard, "selected", return_value=(dict(status="PUBLISHED", family="COV-004"), True)):
                p = reviews.decide(root, scope, "m", "T", "alice", "APPROVE", "checked", 0, "a")
                self.assertEqual(p["state"], "DECISION_PROPOSED")
                self.assertEqual(reviews.read_page(root, scope, "m")["items"][0]["version"], 0)
                reviews.decide(root, scope, "m", "T", "alice", "APPROVE", "checked", 0, "a", p["previewDigest"], True)
                p = reviews.decide(root, scope, "m", "T", "bob", "APPROVE", "checked", 1, "b")
                result = reviews.decide(root, scope, "m", "T", "bob", "APPROVE", "checked", 1, "b", p["previewDigest"], True)
                self.assertEqual(result["state"], "APPROVED")
                with self.assertRaises(ValueError):
                    reviews.decide(root, scope, "m", "T", "unknown", "APPROVE", "x", 2, "c")
