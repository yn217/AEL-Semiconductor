import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import change_workbench as change


class ChangeWorkbenchTests(unittest.TestCase):
    def test_conservative_impact_and_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / ".sael" / "coverage"
            folder.mkdir(parents=True)
            identity = sqlite3.connect(folder / "identity.sqlite3")
            identity.executescript("""
                CREATE TABLE occurrences(occurrence_id,source_id,content_hash,norm_hash,locator,context_hash,kind,text);
                CREATE TABLE lineage(from_occurrence,to_occurrence,relation,decision,supersedes);
                INSERT INTO occurrences VALUES ('a1','s1','old','old','1','ctx','TEXT','old');
                INSERT INTO occurrences VALUES ('a2','s1','new','new','1','ctx','TEXT','Reset中は禁止');
                INSERT INTO occurrences VALUES ('b1','s2','same','same','2','ctx','TEXT','same');
                INSERT INTO occurrences VALUES ('b2','s2','same','same','2','ctx','TEXT','same');
            """)
            identity.close()
            def scope(gen, ids):
                return dict(coverageScopeId="scope", projectId="project", snapshotId=f"r{gen}", profileId="p",
                    generation=gen, inventoryDigest=f"i{gen}", decompositionDigest=f"d{gen}",
                    documents=[dict(sourceId="doc", revisionId=f"r{gen}", sha256=f"h{gen}")],
                    entries=[dict(entryId=o, occurrenceId=o, elementId=s, sourceId="doc") for o, s in ids])
            old = scope(1, [("a1", "s1"), ("b1", "s2")])
            new = scope(2, [("a2", "s1"), ("b2", "s2")])
            with patch.object(change, "old_scope", return_value=old):
                def call(op, actor="author", **p):
                    return change.action(root, new, op, actor, "test", p)
                pid = call("change-build", oldGeneration=1)["planId"]
                while call("change-step", planId=pid, limit=1)["frontier"]:
                    pass
                while not call("change-finalize", planId=pid, limit=1)["complete"]:
                    pass
                summary = call("change-summary", planId=pid)
                self.assertEqual((summary["oldSnapshot"], summary["newSnapshot"], summary["oldGeneration"]), ("r1", "r2", 1))
                self.assertIsNone(call("change-page", planId=pid)["nextOffset"])
                self.assertIsNone(call("change-impact-page", planId=pid)["nextOffset"])
                rows = call("change-impact-page", planId=pid)["items"]
                classes = {r["targetRef"]: r["classification"] for r in rows}
                self.assertEqual(classes, {"a2": "DIRECT_CHANGED", "b2": "POTENTIAL_IMPACT"})
                with self.assertRaises(ValueError):
                    call("change-review-preview", planId=pid)
                preview = call("change-review-preview", "reviewer", planId=pid)
                call("change-review", "reviewer", planId=pid, previewDigest=preview["previewDigest"])
                preview = call("change-apply-preview", planId=pid)
                call("change-apply", planId=pid, previewDigest=preview["previewDigest"])
                self.assertEqual(change.completion_blockers(root, new)[0]["pending"], 2)


if __name__ == "__main__":
    unittest.main()
