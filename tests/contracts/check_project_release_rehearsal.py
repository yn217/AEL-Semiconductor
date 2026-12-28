"""Scoped REM-055 rehearsal using repository FIFO files and disposable SQLite DBs.

The schema bump is a test-only migration, not a production migration approval.
"""
import json
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from sael.project import project_backup as backup
from sael.project.backup_restore import DDL


def rehearse():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = root / "fifo"
        for relative in ("specs/fifo.md", "rtl/sync_fifo.sv", "verif/fifo_sva.sv"):
            dest = project / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / "examples/sync_fifo" / relative, dest)
        manifest = backup.create_backup(project, root / "backup", "sync_fifo")
        restored = backup.restore(root / "backup", root / "restored", "sync_fifo")
        if any(backup.sha256(project / f["relativePath"]) != backup.sha256(root / "restored" / f["relativePath"])
               for f in manifest["files"]):
            raise AssertionError("restored source mismatch")
        databases = []
        for role, definitions in DDL.items():
            path = root / (role + ".db")
            with closing(sqlite3.connect(path)) as db:
                for definition in definitions:
                    db.executescript(definition.read_text(encoding="utf-8"))
                db.commit()
            databases.append(path)
        backup.migrate_databases(databases, {1: "CREATE TABLE rehearsal_marker (id INTEGER PRIMARY KEY)"}, 2)
        release = backup.inspect_migration_release(databases, 2, ("independentReview",))
        if release["verdict"] != "not_evaluated":
            raise AssertionError("independent review must remain pending")
        backup.rollback_databases(databases)
        versions = []
        for path in databases:
            with closing(sqlite3.connect(path)) as db:
                versions.append(db.execute("PRAGMA user_version").fetchone()[0])
        if versions != [1] * len(databases):
            raise AssertionError("rollback version mismatch")
        return {"scope": "FIFO source files and disposable candidate-schema databases",
                "sourceFiles": len(manifest["files"]), "restore": restored["activationState"],
                "databaseCount": len(databases), "migrationTarget": 2, "rollbackVersions": versions,
                "releaseVerdict": release["verdict"], "independentAcceptance": "not_evaluated"}


if __name__ == "__main__":
    print(json.dumps(rehearse(), indent=2))
