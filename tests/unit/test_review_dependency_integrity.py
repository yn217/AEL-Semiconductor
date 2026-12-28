import json
import sqlite3
import unittest

from human_review_store import dependencies
from reference_workbench import scope_binding
from human_review_store import digest


class ReviewDependencyIntegrityTest(unittest.TestCase):
    def test_reopened_transitive_dependency_blocks_approval(self):
        scope = dict(coverageScopeId="C", snapshotId="S", profileId="P", generation=1, documents=[])
        binding = scope_binding(scope)
        src, db = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        try:
            src.execute("CREATE TABLE members(binding,snapshot,id)")
            src.executemany("INSERT INTO members VALUES (?,?,?)", [(binding, "M", "B"), (binding, "M", "C")])
            db.execute("CREATE TABLE decisions(binding,metric,member,version,body)")
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?)",
                       (binding, "M", digest([binding, "M", "B", "P"]), 1, json.dumps(dict(state="APPROVED"))))
            policy = dict(reviewQueue={binding: {"M": {"A": dict(dependencies=["B"]),
                                                         "B": dict(dependencies=["C"])}}})
            result = dependencies(scope, "M", "A", policy, "P", src, db)
            self.assertTrue(result["blocked"])
            self.assertEqual({d["target"]: d["state"] for d in result["dependencies"]},
                             {"B": "APPROVED", "C": "PENDING"})
            policy["reviewQueue"][binding]["M"]["C"] = dict(dependencies=["A"])
            with self.assertRaisesRegex(ValueError, "cyclic"):
                dependencies(scope, "M", "A", policy, "P", src, db)
        finally:
            src.close()
            db.close()
