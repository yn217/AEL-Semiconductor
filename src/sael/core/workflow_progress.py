"""Snapshot-bound, manually recorded workflow progress. Never grants approval."""
import json
import sqlite3
import time

from security_confidentiality import check_relative_path

SCENARIOS = tuple("SC-%02d" % n for n in range(1, 21))
STATES = ("IN_PROGRESS", "BLOCKED", "COMPLETE")


def connect(root):
    path = check_relative_path(root, ".sael/workflow-progress.sqlite3")
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, ".sael/workflow-progress.sqlite3" + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.execute("""CREATE TABLE IF NOT EXISTS progress (
        snapshot TEXT, profile TEXT, scenario TEXT, version INTEGER, state TEXT,
        note TEXT, refs TEXT, at REAL, PRIMARY KEY(snapshot,profile,scenario,version))""")
    return db


def read(root, snapshot, profile, scenario):
    if scenario not in SCENARIOS or not snapshot or not profile:
        raise ValueError("invalid workflow context")
    db = connect(root)
    try:
        row = db.execute("""SELECT version,state,note,refs FROM progress
            WHERE snapshot=? AND profile=? AND scenario=? ORDER BY version DESC LIMIT 1""",
            (snapshot, profile, scenario)).fetchone()
        return dict(version=row[0], state=row[1], note=row[2], refs=json.loads(row[3])) if row else dict(
            version=0, state="IN_PROGRESS", note="", refs=[])
    finally:
        db.close()


def write(root, snapshot, profile, scenario, version, state, note, refs):
    if (scenario not in SCENARIOS or not snapshot or not profile or type(version) is not int or version < 0
        or state not in STATES or not isinstance(note, str) or len(note) > 4096
        or not isinstance(refs, list) or len(refs) > 100
        or any(not isinstance(r, str) or not r.strip() or len(r) > 256 for r in refs)):
        raise ValueError("invalid workflow progress")
    if state in ("BLOCKED", "COMPLETE") and not note.strip():
        raise ValueError("reason required")
    if state == "COMPLETE" and not refs:
        raise ValueError("completion evidence reference required")
    db = connect(root)
    try:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("""SELECT MAX(version) FROM progress
            WHERE snapshot=? AND profile=? AND scenario=?""", (snapshot, profile, scenario)).fetchone()[0] or 0
        if current != version:
            raise ValueError("workflow progress changed; reload")
        db.execute("INSERT INTO progress VALUES (?,?,?,?,?,?,?,?)",
                   (snapshot, profile, scenario, version + 1, state, note, json.dumps(refs), time.time()))
        db.commit()
        return dict(version=version + 1, state=state, note=note, refs=refs)
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
