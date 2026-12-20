"""Immutable local integer partition proposals, scoped to a snapshot."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from integer_partitions import preview
from model_loader import safe_path
from plan_assessments import _key


def _path(root):
    for suffix in ("", "-journal", "-wal", "-shm"):
        safe_path(root, ".sael-workbench/partition-drafts.sqlite" + suffix)
    return safe_path(root, ".sael-workbench/partition-drafts.sqlite")


def list_drafts(model, requirement, acceptance, viewpoint):
    _key(model, requirement, acceptance, viewpoint)
    path = _path(model.root)
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='draft'").fetchone():
            return []
        rows = db.execute("SELECT payload FROM draft WHERE profile=? AND snapshot=? AND requirement=? "
                          "AND acceptance=? AND viewpoint=? ORDER BY created DESC LIMIT 100",
                          (model.profile, model.snapshot_id, requirement, acceptance, viewpoint))
        return [json.loads(row[0]) for row in rows]


def save(model, body):
    if set(body) != {"proposal", "scopeDigest", "actor", "reason"}:
        raise ValueError("Invalid partition draft request")
    for key, limit in (("actor", 100), ("reason", 2000)):
        if not isinstance(body[key], str) or not 1 <= len(body[key].strip()) <= limit:
            raise ValueError("Actor and reason are required")
    proposal = body["proposal"]
    if not isinstance(proposal, dict):
        raise ValueError("Invalid proposal")
    result = preview(model, proposal)
    if result["scopeDigest"] != body["scopeDigest"]:
        raise ValueError("Partition preview changed")
    payload = dict(status="draft", proposal=proposal, result=result, actor=body["actor"].strip(),
                   reason=body["reason"].strip(), createdAt=datetime.now(timezone.utc).isoformat())
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    key = (model.profile, model.snapshot_id, proposal["requirementId"], proposal["acceptanceId"], proposal["viewpoint"])
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS draft (profile TEXT, snapshot TEXT, requirement TEXT, "
                   "acceptance TEXT, viewpoint TEXT, digest TEXT, created TEXT, payload TEXT NOT NULL, "
                   "PRIMARY KEY(profile,snapshot,requirement,acceptance,viewpoint,digest))")
        existing = db.execute("SELECT payload FROM draft WHERE profile=? AND snapshot=? AND requirement=? "
                              "AND acceptance=? AND viewpoint=? AND digest=?", (*key, result["scopeDigest"])).fetchone()
        if existing:
            return json.loads(existing[0])
        db.execute("INSERT INTO draft VALUES (?,?,?,?,?,?,?,?)", (*key, result["scopeDigest"], payload["createdAt"],
                   json.dumps(payload, ensure_ascii=False, sort_keys=True)))
    return payload
