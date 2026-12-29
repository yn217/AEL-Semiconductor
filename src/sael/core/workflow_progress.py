"""Snapshot-bound, manually recorded workflow progress. Never grants approval."""
import json
import sqlite3
import time

from security_confidentiality import check_relative_path

SCENARIOS = tuple("SC-%02d" % n for n in range(1, 21))
STATES = ("IN_PROGRESS", "BLOCKED", "COMPLETE")


def target_scope(target):
    if target is None:
        return None
    if not isinstance(target, str) or len(target) > 1024:
        raise ValueError("invalid workflow target")
    try:
        parts = json.loads(target)
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid workflow target") from exc
    if (not isinstance(parts, list) or len(parts) != 4 or
            any(p is not None and (not isinstance(p, str) or not p or len(p) > 256) for p in parts)):
        raise ValueError("invalid workflow target")
    return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def connect(root):
    path = check_relative_path(root, ".sael/workflow-progress.sqlite3")
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, ".sael/workflow-progress.sqlite3" + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.execute("""CREATE TABLE IF NOT EXISTS progress (
        snapshot TEXT, profile TEXT, scenario TEXT, version INTEGER, state TEXT,
        note TEXT, refs TEXT, at REAL, PRIMARY KEY(snapshot,profile,scenario,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS target_progress (
        snapshot TEXT, profile TEXT, scenario TEXT, target TEXT, version INTEGER, state TEXT,
        note TEXT, refs TEXT, at REAL, PRIMARY KEY(snapshot,profile,scenario,target,version))""")
    return db


def read(root, snapshot, profile, scenario, target=None):
    if scenario not in SCENARIOS or not snapshot or not profile:
        raise ValueError("invalid workflow context")
    target = target_scope(target)
    db = connect(root)
    try:
        table = "target_progress" if target is not None else "progress"
        clause = " AND target=?" if target is not None else ""
        args = (snapshot, profile, scenario) + ((target,) if target is not None else ())
        row = db.execute(f"SELECT version,state,note,refs FROM {table} "
                         f"WHERE snapshot=? AND profile=? AND scenario=?{clause} "
                         "ORDER BY version DESC LIMIT 1", args).fetchone()
        return dict(version=row[0], state=row[1], note=row[2], refs=json.loads(row[3])) if row else dict(
            version=0, state="IN_PROGRESS", note="", refs=[])
    finally:
        db.close()


def write(root, snapshot, profile, scenario, version, state, note, refs, target=None):
    if (scenario not in SCENARIOS or not snapshot or not profile or type(version) is not int or version < 0
        or state not in STATES or not isinstance(note, str) or len(note) > 4096
        or not isinstance(refs, list) or len(refs) > 100
        or any(not isinstance(r, str) or not r.strip() or len(r) > 256 for r in refs)):
        raise ValueError("invalid workflow progress")
    if state in ("BLOCKED", "COMPLETE") and not note.strip():
        raise ValueError("reason required")
    if state == "COMPLETE" and not refs:
        raise ValueError("completion evidence reference required")
    target = target_scope(target)
    db = connect(root)
    try:
        db.execute("BEGIN IMMEDIATE")
        table = "target_progress" if target is not None else "progress"
        clause = " AND target=?" if target is not None else ""
        args = (snapshot, profile, scenario) + ((target,) if target is not None else ())
        current = db.execute(f"SELECT MAX(version) FROM {table} "
                             f"WHERE snapshot=? AND profile=? AND scenario=?{clause}", args).fetchone()[0] or 0
        if current != version:
            raise ValueError("workflow progress changed; reload")
        values = args + (version + 1, state, note, json.dumps(refs), time.time())
        placeholders = ",".join("?" for _ in values)
        db.execute(f"INSERT INTO {table} VALUES ({placeholders})", values)
        db.commit()
        return dict(version=version + 1, state=state, note=note, refs=refs)
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
