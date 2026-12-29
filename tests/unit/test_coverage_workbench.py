import tempfile
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

import coverage_workbench as wb
from coverage_sources import member


def bind_fixture(scope):
    scope.setdefault("projectId", "project")
    scope.update(inventoryDigest="inventory", decompositionDigest="decomposition", policyVersion="policy")
    for document in scope["documents"]:
        document.setdefault("registration", "REGISTERED")
    for unit in scope["units"]:
        unit.setdefault("kind", "page")
    for entry in scope["entries"]:
        entry.setdefault("processingState", "PENDING")
        if entry.get("processingState") == "COMPLETE":
            entry.setdefault("attemptRefs", ["attempt-" + entry["entryId"]])
    return scope


class CoverageWorkbenchTests(unittest.TestCase):
    def test_completion_residual_counts_approval_exclusion_union(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            db = wb.open_db(tmp)
            try:
                db.executemany("INSERT INTO members(binding,snapshot,id,ordinal,processed,approved,excluded) "
                               "VALUES (?,?,?,?,?,?,?)",
                               [("b", "s", "a", 0, 1, 1, 1), ("b", "s", "b", 1, 0, 0, 1),
                                ("b", "s", "c", 2, 0, 0, 0)])
                db.execute("INSERT INTO counters VALUES (?,?,?,?,?,?,?,?)", ("b", "s", 3, 1, 1, 1, 2, 1))
                stats = wb._stats(db, "b", "s", "PROCESSED", "FIXED", [])
                self.assertEqual((stats["remaining"], stats["completionRemaining"]), (2, 1))
            finally:
                db.close()

    def test_historical_comparison_is_scope_bound(self):
        scope = dict(coverageScopeId="scope", projectId="project", snapshotId="old", profileId="p",
            generation=1, storeVersion=1, denominatorState="FIXED",
            documents=[dict(sourceId="d", revisionId="r", sha256="h")],
            units=[dict(unitRef="d:1", sourceId="d", decomposition="COMPLETE")],
            entries=[dict(entryId="e", sourceId="d", unitRef="d:1", processingRole="PRIMARY")])
        bind_fixture(scope)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            call = lambda op, **p: wb.action(tmp, scope, op, "user", "reason", p)
            old = call("coverage-start", family="COV-003", axis="PROCESSED")["snapshotId"]
            call("coverage-advance", snapshotId=old)
            scope["snapshotId"] = "new"
            scope["entries"].append(dict(entryId="e2", sourceId="d", unitRef="d:1", processingRole="PRIMARY",
                                         processingState="PENDING"))
            new = call("coverage-start", family="COV-003", axis="PROCESSED")["snapshotId"]
            call("coverage-advance", snapshotId=new)
            history = call("coverage-history")["snapshots"]
            binding = next(x["binding"] for x in history if x["snapshotId"] == old)
            self.assertEqual(call("coverage-compare", snapshotId=new, otherSnapshotId=old, otherBinding=binding)["removed"], 1)
            scope["projectId"] = "other"
            with self.assertRaises(ValueError):
                call("coverage-page", snapshotId=old, historyBinding=binding)

    def test_audited_delta_matches_recompute(self):
        scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1, storeVersion=1,
            denominatorState="FIXED", documents=[dict(sourceId="d", revisionId="r", sha256="h")],
            units=[dict(unitRef="d:1", sourceId="d", decomposition="COMPLETE")],
            entries=[dict(entryId="e", sourceId="d", unitRef="d:1", processingRole="PRIMARY", processingState="PENDING")])
        bind_fixture(scope)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, ".sael", "coverage")
            folder.mkdir(parents=True)
            source = sqlite3.connect(folder / "source.sqlite3")
            source.execute("CREATE TABLE audit_events(scope_id,generation,version,event,entry_id)")
            source.execute("INSERT INTO audit_events VALUES ('scope',1,2,'ENTRY_CHANGED','e')")
            source.commit()
            source.close()
            call = lambda op, **p: wb.action(tmp, scope, op, "user", "reason", p)
            sid = call("coverage-start", family="COV-003", axis="PROCESSED")["snapshotId"]
            call("coverage-advance", snapshotId=sid)
            scope["storeVersion"] = 2
            scope["entries"][0].update(processingState="COMPLETE", inputDigest="x", resultInputDigest="x",
                                       attemptRefs=["attempt-e"])
            refreshed = call("coverage-refresh", snapshotId=sid)
            self.assertEqual(refreshed["stats"]["numerator"], 1)
            self.assertTrue(call("coverage-verify", snapshotId=refreshed["snapshotId"])["matches"])
            self.assertEqual(call("coverage-compare", snapshotId=sid,
                                  otherSnapshotId=refreshed["snapshotId"])["changed"], 1)

    def test_snapshot_resume_and_axes(self):
        scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1, storeVersion=1,
            documents=[dict(sourceId="d", revisionId="r", sha256="h", registration="REGISTERED")],
            units=[dict(unitRef="d:1", sourceId="d", decomposition="COMPLETE")],
            entries=[dict(entryId="e1", sourceId="d", unitRef="d:1", processingRole="PRIMARY",
                          processingState="COMPLETE", inputDigest="x", resultInputDigest="x", reviewState="PENDING"),
                     dict(entryId="e2", sourceId="d", unitRef="d:1", processingRole="PRIMARY", processingState="PARTIAL")])
        bind_fixture(scope)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            call = lambda op, **p: wb.action(tmp, scope, op, "user", "reason", p)
            start = call("coverage-start", family="COV-003", axis="PROCESSED")
            sid = start["snapshotId"]
            call("coverage-advance", snapshotId=sid, size=1)
            call("coverage-cancel", snapshotId=sid)
            self.assertEqual(call("coverage-resume", snapshotId=sid)["status"], "BUILDING")
            done = call("coverage-advance", snapshotId=sid, size=1)
            self.assertEqual((done["stats"]["numerator"], done["stats"]["denominator"]), (1, 2))
            self.assertEqual(call("coverage-page", snapshotId=sid)["items"][0]["id"], "e2")
            self.assertEqual(call("coverage-page", snapshotId=sid, axis="APPROVED")["filteredTotal"], 2)
            self.assertEqual(call("coverage-groups", snapshotId=sid)["groups"][0]["denominator"], 2)

    def test_unknown_and_changed_source(self):
        scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1, documents=[])
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            call = lambda op, **p: wb.action(tmp, scope, op, "user", "reason", p)
            blocked = call("coverage-start", family="COV-023", axis="APPROVED")
            self.assertEqual(blocked["state"], "UNKNOWN")
            self.assertIsNone(blocked["total"])
            desc = dict(token="a", state="FIXED", total=1, blockers=[])
            with patch.object(wb, "describe", return_value=(desc, lambda a, b: [member("x")])):
                sid = call("coverage-start", family="COV-001", axis="PROCESSED")["snapshotId"]
            with patch.object(wb, "describe", return_value=(dict(desc, token="b"), lambda a, b: [])):
                with self.assertRaises(ValueError):
                    call("coverage-advance", snapshotId=sid)


if __name__ == "__main__":
    unittest.main()
