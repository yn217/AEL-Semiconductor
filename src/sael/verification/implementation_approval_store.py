"""Local, versioned implementation decisions, separate from link approval."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3

from security_confidentiality import check_relative_path


def _path(root):
    name = ".sael-workbench/implementation-approval.sqlite3"
    path = check_relative_path(root, name)
    for suffix in ("-journal", "-wal", "-shm"):
        check_relative_path(root, name + suffix)
    return path


def decisions(model, pattern, kind, target=None):
    path = _path(model.root)
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        # SQLite's single MAX selects the body from the same unique version.
        query = "SELECT obligation,MAX(version),body FROM decisions WHERE pattern=? AND kind=? AND profile=?"
        args = (pattern, kind, model.profile)
        if target is not None:
            query += " AND obligation=?"
            args += (target,)
        rows = db.execute(query + " GROUP BY obligation", args)
        return {oid: dict(json.loads(body), version=version) for oid, version, body in rows}


def write(model, index, payload, actor):
    from sael.verification.implementation_coverage_projection import project
    fields = {"patternId", "kind", "obligationId", "basis", "version", "key", "decision", "reason"}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ValueError("Invalid implementation decision")
    p = payload
    if (any(not isinstance(p[k], str) or not p[k] for k in ("patternId", "kind", "obligationId", "basis"))
            or p["decision"] not in ("APPROVE", "EXCLUDE", "REOPEN") or type(p["version"]) is not int
            or p["version"] < 0 or not isinstance(p["reason"], str) or not p["reason"].strip()
            or len(p["reason"]) > 2000 or not isinstance(p["key"], str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", p["key"]) or not actor):
        raise ValueError("Invalid implementation decision")
    # Resolve the current evidence, including changes to semantic judgments.
    page = project(model, index, p["patternId"], p["kind"], target=p["obligationId"])
    row = next(iter(page["items"]), None)
    if not row or row["basis"] != p["basis"]:
        raise ValueError("Decision basis changed")
    if p["decision"] == "APPROVE" and row["missingRoles"]:
        raise ValueError("Required implementation evidence is incomplete")
    digest = sha256(json.dumps([p, actor], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    path = _path(model.root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15, isolation_level=None)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS decisions (
          pattern TEXT, kind TEXT, profile TEXT, obligation TEXT, version INTEGER,
          request_key TEXT UNIQUE, digest TEXT, body TEXT,
          PRIMARY KEY(pattern,kind,profile,obligation,version))""")
        db.execute("BEGIN IMMEDIATE")
        try:
            prior = db.execute("SELECT digest,body FROM decisions WHERE request_key=?", (p["key"],)).fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("Idempotency key reused")
                db.execute("COMMIT")
                return json.loads(prior[1])
            args = (p["patternId"], p["kind"], model.profile, p["obligationId"])
            version = db.execute("SELECT COALESCE(MAX(version),0) FROM decisions WHERE pattern=? AND kind=? AND profile=? AND obligation=?", args).fetchone()[0]
            if version != p["version"]:
                raise ValueError("Decision version conflict")
            result = dict(p, version=version+1, actor=actor, snapshotId=model.snapshot_id,
                          profileId=model.profile, at=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?)",
                       (*args, version+1, p["key"], digest, json.dumps(result, ensure_ascii=False)))
            db.execute("COMMIT")
            return result
        except BaseException:
            db.execute("ROLLBACK")
            raise
