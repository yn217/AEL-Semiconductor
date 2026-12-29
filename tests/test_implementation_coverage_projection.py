from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sael.verification import implementation_coverage_projection as projection


class ProjectionTest(unittest.TestCase):
    def test_current_confirmations_only(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / ".sael-workbench"
            path.mkdir()
            with closing(sqlite3.connect(path / "verification-semantic.sqlite3")) as db:
                db.execute("CREATE TABLE judgment(trace TEXT,aspect TEXT,version INTEGER,body TEXT)")
                for tid in ("current", "stale"):
                    for aspect in projection.ASPECTS:
                        body = dict(snapshotId="s" if tid == "current" else "old",
                                    profileId="p", traceDigest=tid, state="MATCH")
                        db.execute("INSERT INTO judgment VALUES (?,?,?,?)", (tid, aspect, 1, json.dumps(body)))
                db.commit()
            records = {"vp": dict(kind="VerificationPattern", profiles=["p"],
                                  expected=[dict(id="cp", obligationRefs=["a", "b"])]),
                       **{tid: dict(role="ASSERTION", **{"from": dict(fieldId="cp")})
                          for tid in ("current", "stale")}}
            model = SimpleNamespace(root=root, profile="p", records=records)
            def ctx(model, tid):
                return dict(snapshotId="s", profileId="p", traceDigest=tid,
                            eligible=True, reviewState="approved")
            with patch.object(projection, "context", side_effect=ctx):
                result = projection.project(model, {"vp": ["stale", "current"]}, "vp", "temporal")
            self.assertEqual(result["implemented"], 2)
            self.assertIsNone(result["approved"])
            with patch.object(projection, "context", side_effect=ctx):
                result = projection.project(model, {"vp": ["stale"]}, "vp", "temporal")
            self.assertEqual(result["implemented"], 0)
            self.assertEqual(result["items"][0]["missingRoles"], ["ASSERTION"])


if __name__ == "__main__":
    unittest.main()

