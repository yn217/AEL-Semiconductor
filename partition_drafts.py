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


def _has_reviews(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone())


def _reviewed(db, key, payload, has_reviews):
    if has_reviews:
        row = db.execute("SELECT payload FROM review WHERE profile=? AND snapshot=? AND requirement=? "
                         "AND acceptance=? AND viewpoint=? AND digest=?", key).fetchone()
        if row:
            review = json.loads(row[0])
            return dict(payload, status=review["decision"], review=review)
    return payload


def list_drafts(model, requirement, acceptance, viewpoint):
    _key(model, requirement, acceptance, viewpoint)
    path = _path(model.root)
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='draft'").fetchone():
            return []
        key = (model.profile, model.snapshot_id, requirement, acceptance, viewpoint)
        rows = db.execute("SELECT digest,payload FROM draft WHERE profile=? AND snapshot=? AND requirement=? "
                          "AND acceptance=? AND viewpoint=? ORDER BY created DESC LIMIT 100",
                          key).fetchall()
        has_reviews = _has_reviews(db)
        return [_reviewed(db, (*key, digest), json.loads(payload), has_reviews) for digest, payload in rows]


def approved(model, requirement, acceptance, viewpoint, digests):
    import re
    _key(model, requirement, acceptance, viewpoint)
    if (not isinstance(digests, list) or not 1 <= len(digests) <= 32
            or any(not isinstance(d, str) or not re.fullmatch(r"[a-f0-9]{64}", d) for d in digests)
            or len(set(digests)) != len(digests)):
        raise ValueError("Select 1..32 distinct partition digests")
    path = _path(model.root)
    if not path.exists():
        raise ValueError("No approved partitions")
    key = (model.profile, model.snapshot_id, requirement, acceptance, viewpoint)
    results = []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not _has_reviews(db):
            raise ValueError("No approved partitions")
        for digest in digests:
            row = db.execute("SELECT payload FROM draft WHERE profile=? AND snapshot=? AND requirement=? "
                             "AND acceptance=? AND viewpoint=? AND digest=?", (*key, digest)).fetchone()
            if not row:
                raise ValueError("Partition missing for this snapshot and target")
            payload = _reviewed(db, (*key, digest), json.loads(row[0]), True)
            if payload["status"] != "approved" or preview(model, payload["proposal"])["scopeDigest"] != digest:
                raise ValueError("Partition is not approved for this scope")
            results.append(payload["result"])
    if len({r["axis"] for r in results}) != len(results):
        raise ValueError("Select only one partition set per axis")
    return results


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
            return _reviewed(db, (*key, result["scopeDigest"]), json.loads(existing[0]), _has_reviews(db))
        db.execute("INSERT INTO draft VALUES (?,?,?,?,?,?,?,?)", (*key, result["scopeDigest"], payload["createdAt"],
                   json.dumps(payload, ensure_ascii=False, sort_keys=True)))
    return payload


def review(model, body):
    from plan_assessments import Conflict
    if set(body) != {"snapshotId", "requirementId", "acceptanceId", "viewpoint", "scopeDigest",
                     "decision", "actor", "reason"}:
        raise ValueError("Invalid partition review")
    if body["snapshotId"] != model.snapshot_id:
        raise Conflict("Snapshot changed")
    _key(model, body["requirementId"], body["acceptanceId"], body["viewpoint"])
    if (body["decision"] not in ("approved", "rejected") or
            any(not isinstance(body[k], str) or not 1 <= len(body[k].strip()) <= limit
                for k, limit in (("actor", 100), ("reason", 2000))) or
            not isinstance(body["scopeDigest"], str)):
        raise ValueError("Invalid review decision, actor or reason")
    key = (model.profile, model.snapshot_id, body["requirementId"], body["acceptanceId"],
           body["viewpoint"], body["scopeDigest"])
    path = _path(model.root)
    if not path.exists():
        raise Conflict("Partition draft missing")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM draft WHERE profile=? AND snapshot=? AND requirement=? "
                         "AND acceptance=? AND viewpoint=? AND digest=?", key).fetchone()
        if not row:
            raise Conflict("Partition draft missing")
        payload = json.loads(row[0])
        if payload["actor"].casefold() == body["actor"].strip().casefold():
            raise ValueError("A different reviewer is required")
        if _has_reviews(db) and _reviewed(db, key, payload, True)["status"] != "draft":
            raise Conflict("Partition draft already reviewed")
        # Revalidate the proposal and evidence against the current snapshot.
        if preview(model, payload["proposal"])["scopeDigest"] != body["scopeDigest"]:
            raise Conflict("Partition scope changed")
        db.execute("CREATE TABLE IF NOT EXISTS review (profile TEXT, snapshot TEXT, requirement TEXT, "
                   "acceptance TEXT, viewpoint TEXT, digest TEXT, payload TEXT NOT NULL, "
                   "PRIMARY KEY(profile,snapshot,requirement,acceptance,viewpoint,digest))")
        decision = dict(decision=body["decision"], actor=body["actor"].strip(), reason=body["reason"].strip(),
                        createdAt=datetime.now(timezone.utc).isoformat())
        db.execute("INSERT INTO review VALUES (?,?,?,?,?,?,?)", (*key, json.dumps(decision, ensure_ascii=False)))
        return dict(payload, status=decision["decision"], review=decision)
