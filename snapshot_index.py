"""Build db/index-v1.sql into a staging DB and publish it atomically (docs/20, docs/28 §3)."""
import json
import os
import sqlite3
from pathlib import Path

DDL_PATH = Path(__file__).resolve().parent / "db" / "index-v1.sql"
USER_VERSION = 1
TABLES = ("snapshot", "record", "artifact", "anchor", "anchor_span", "trace", "trace_anchor",
          "pattern_checkpoint", "obligation", "checkpoint_obligation", "evidence_result", "diagnostic")


class IndexBuildError(Exception):
    pass


class IndexBusy(IndexBuildError):
    pass


def _insert(db, table, rows):
    for row in rows:
        cols = list(row)
        db.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                   [row[c] for c in cols])


def _write(path, snapshot, tables, cancel):
    db = sqlite3.connect(path, isolation_level=None)
    try:
        db.executescript(DDL_PATH.read_text(encoding="utf8"))
        if db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise IndexBuildError("foreign_keys could not be enabled")
        db.execute("BEGIN")
        _insert(db, "snapshot", [dict(snapshot, state="indexing")])
        sid = snapshot["snapshot_id"]
        for table in TABLES[1:]:
            _insert(db, table, [dict(r, snapshot_id=sid) for r in tables.get(table, [])])
            if cancel and cancel():
                raise IndexBuildError("canceled")
        for r in tables.get("search_fts", []):
            db.execute("INSERT INTO search_fts(snapshot_id,entity_id,title,body,identifiers) VALUES(?,?,?,?,?)",
                       (sid, r["entity_id"], r["title"], r.get("body", ""), r.get("identifiers", "")))
        bad = db.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise IndexBuildError(f"foreign_key_check failed: {bad[:5]}")
        db.execute("UPDATE snapshot SET state=? WHERE snapshot_id=?", (snapshot.get("state", "ready"), sid))
        db.execute("COMMIT")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise IndexBuildError("integrity_check failed")
        db.execute(f"PRAGMA user_version = {USER_VERSION}")
    finally:
        db.close()
    fd = os.open(path, os.O_RDWR)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def build_index(db_path, snapshot, tables, cancel=None, before_publish=None):
    """Write a complete DB beside db_path and os.replace it in. On any failure the old DB stays."""
    db_path = Path(db_path)
    lock = db_path.with_name(db_path.name + ".lock")
    staging = db_path.with_name(db_path.name + ".staging")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise IndexBusy("another index build is running") from None
    os.close(fd)
    try:
        if staging.exists():
            staging.unlink()
        try:
            _write(staging, snapshot, tables, cancel)
            if before_publish:
                before_publish()
            if cancel and cancel():
                raise IndexBuildError("canceled")
            os.replace(staging, db_path)
        except BaseException:
            for suffix in ("", "-journal", "-wal", "-shm"):
                p = staging.with_name(staging.name + suffix)
                if p.exists():
                    p.unlink()
            raise
    finally:
        lock.unlink()
    return db_path


def logical_dump(db_path):
    """Content of every table except snapshot.created_at, order-independent, for rebuild comparison."""
    db = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        out = {}
        for t in TABLES + ("search_fts",):
            cur = db.execute(f"SELECT * FROM {t}")
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur]
            if t == "snapshot":
                for r in rows:
                    r.pop("created_at")
            out[t] = sorted(json.dumps(r, sort_keys=True) for r in rows)
        out["user_version"] = db.execute("PRAGMA user_version").fetchone()[0]
        return out
    finally:
        db.close()
