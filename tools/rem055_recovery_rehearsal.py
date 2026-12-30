"""Offline REM-055 rehearsal using the repository's real SQLite index DDL.

All writes are confined to a temporary directory. No release is published.
Run with: python tools/rem055_recovery_rehearsal.py
"""
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import project_backup as backup


def inspect(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return dict(version=db.execute("PRAGMA user_version").fetchone()[0],
                    integrity=db.execute("PRAGMA integrity_check").fetchone()[0],
                    foreignKeys=db.execute("PRAGMA foreign_key_check").fetchall(),
                    snapshots=db.execute("SELECT snapshot_id FROM snapshot ORDER BY snapshot_id").fetchall())


def rehearse():
    base = (ROOT / "contracts/db/index-v1.sql").read_text(encoding="utf-8")
    ddl = (ROOT / "contracts/db/combination-index-v2.sql").read_text(encoding="utf-8")
    # The migration runner owns the transaction around this DDL.
    upgrade = "\n".join(line for line in ddl.splitlines() if line.strip().upper() not in ("BEGIN;", "COMMIT;"))
    with tempfile.TemporaryDirectory(prefix="sael-rem055-") as temporary:
        root = Path(temporary)
        project = root / "project"
        project.mkdir()
        for name in ("primary.db", "secondary.db"):
            with closing(sqlite3.connect(project / name)) as db:
                db.executescript(base)
                db.execute("INSERT INTO snapshot VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (name, "rem055-rehearsal", "r1", 0, "profile", "digest", "parser", 1, "2026-01-01", "ready"))
                db.commit()
        manifest = backup.create_backup(project, root / "backup", "rem055-rehearsal")
        backup.verify_backup(root / "backup")
        backup.restore(root / "backup", root / "restored", "rem055-rehearsal")
        paths = [root / "restored" / n for n in ("primary.db", "secondary.db")]
        before = [inspect(p) for p in paths]
        try:
            backup.migrate_databases(paths, {1: upgrade}, 2, interrupt_after=1)
        except backup.BackupError as exc:
            interrupted = exc.code == "interrupted"
        else:
            interrupted = False
        interruption_safe = interrupted and [inspect(p) for p in paths] == before
        backup.migrate_databases(paths, {1: upgrade}, 2)
        migrated = [inspect(p) for p in paths]
        backup.rollback_databases(paths)
        rolled_back = [inspect(p) for p in paths] == before
        checks = dict(backup_verified=bool(manifest["scopeDigest"]),
                      interruption_safe=interruption_safe,
                      migrated=all(d["version"] == 2 and d["integrity"] == "ok" and not d["foreignKeys"]
                                   and d["snapshots"] == old["snapshots"] for d, old in zip(migrated, before)),
                      rollback_verified=rolled_back, independent_review=None)
        return dict(scope="temporary copies of repository index schemas", inputVersions=[d["version"] for d in before],
                    migratedVersions=[d["version"] for d in migrated], checks=checks,
                    release=backup.release_decision(checks, required_checks=checks),
                    limitations=["No production project or independent acceptance was exercised."])


if __name__ == "__main__":
    print(json.dumps(rehearse(), indent=2))
