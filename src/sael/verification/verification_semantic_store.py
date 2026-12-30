"""Versioned local human review of a registered verification implementation link."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3

import model_loader
import reviews
from security_confidentiality import check_relative_path
from rtl_semantic_review import SEMANTIC_STATES
from sael.verification.plan_coverage import expectation_defined
from sael.verification.verification_impl_review import ROLE_ASPECTS, compare_role_aspects

ASPECTS = ("precondition", "stimulus", "ordering", "observation", "sample_phase", "oracle",
           "latency", "reset", "termination", "constraint", "handshake", "transaction_id",
           "comparison_mask", "unknown_values", "timeout", "configuration", "vacuity")


def context(model, trace_id):
    trace = model.records.get(trace_id, {})
    if (trace.get("kind") != "Trace" or trace.get("relation") not in {"observed_by", "verified_by", "realized_by"}
            or model.profile not in trace.get("scope", ())):
        raise ValueError("Active verification trace required")
    source = trace["from"]
    pattern = model.records.get(source["id"], {})
    artifact = model.records.get(trace["to"]["id"], {})
    if pattern.get("kind") != "VerificationPattern" or artifact.get("kind") != "Artifact":
        raise ValueError("Pattern to artifact trace required")
    info = reviews.describe(model, trace)
    role = str(trace.get("role") or "").upper()
    role = role if role in ROLE_ASPECTS else None
    anchors = [dict(id=a["anchorId"], span=model.anchor_spans[a["anchorId"]]) for a in trace["anchors"]
               if a["anchorId"] in model.resolved and model.records[a["anchorId"]].get("artifact") == artifact["id"]]
    expected = [c for c in pattern.get("expected", []) if not source.get("fieldId") or c["id"] == source["fieldId"]]
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, traceId=trace_id,
                traceDigest=info["targetDigest"], reviewState=info["reviewState"],
                patternId=pattern["id"], preconditions=pattern.get("preconditions", []),
                stimulus=pattern.get("stimulus", []), expected=expected,
                expectationDefined=bool(expected) and all(expectation_defined(c.get("expected")) for c in expected),
                artifactId=artifact["id"], path=artifact.get("path"), anchors=anchors,
                relation=trace["relation"], artifactKind=artifact.get("artifactKind"),
                sourceHash=getattr(model.sources.get(artifact["id"]), "hash", None),
                role=role, eligible=info["canApprove"] and bool(anchors) and role is not None,
                aspects=list(ROLE_ASPECTS[role]) if role else [],
                roleAspects={role: ROLE_ASPECTS[role]} if role else {})


def preview(model, trace_id, digest, role, observed, expected):
    ctx = context(model, trace_id)
    if ctx["traceDigest"] != digest:
        raise ValueError("Trace changed")
    if role not in ROLE_ASPECTS or not isinstance(observed, dict) or not isinstance(expected, dict):
        raise ValueError("Invalid aspect comparison")
    if ctx.get("role") and ctx["role"] != role:
        raise ValueError("Role differs from registered trace")
    if (set(observed) | set(expected)) - set(ROLE_ASPECTS[role]):
        raise ValueError("Unexpected role aspect")
    return dict(compare_role_aspects(role, observed, expected), traceId=trace_id,
                traceDigest=digest, snapshotId=model.snapshot_id)


def _db(root):
    name = ".sael-workbench/verification-semantic.sqlite3"
    path = check_relative_path(root, name)
    for suffix in ("-journal", "-wal", "-shm"):
        check_relative_path(root, name + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS judgment (
        trace TEXT, aspect TEXT, version INTEGER, request_key TEXT UNIQUE, digest TEXT NOT NULL,
        body TEXT NOT NULL, PRIMARY KEY(trace,aspect,version));
      CREATE TABLE IF NOT EXISTS scoped_judgment (
        profile TEXT NOT NULL, trace TEXT NOT NULL, aspect TEXT NOT NULL, version INTEGER NOT NULL,
        request_key TEXT UNIQUE, digest TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(profile,trace,aspect,version));
    """)
    if db.execute("PRAGMA user_version").fetchone()[0] < 1:
        try:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] < 1:
                for row in db.execute("SELECT trace,aspect,version,request_key,digest,body FROM judgment"):
                    profile = json.loads(row[5]).get("profileId")
                    if isinstance(profile, str) and profile:
                        db.execute("INSERT OR IGNORE INTO scoped_judgment VALUES (?,?,?,?,?,?,?)", (profile, *row))
                db.execute("PRAGMA user_version=1")
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            db.close()
            raise
    return db


def _current(db, ctx, aspect):
    row = db.execute("SELECT version,body FROM scoped_judgment WHERE profile=? AND trace=? AND aspect=? ORDER BY version DESC LIMIT 1",
                     (ctx["profileId"], ctx["traceId"], aspect)).fetchone()
    if not row:
        return dict(version=0, state="UNKNOWN", freshness="NONE")
    body = json.loads(row[1])
    fresh = all(body.get(k) == ctx[k] for k in ("snapshotId", "profileId", "traceDigest"))
    return dict(body, version=row[0], freshness="CURRENT" if fresh else "STALE",
                state=body["state"] if fresh else "UNKNOWN")


def read(model, trace_id):
    ctx = context(model, trace_id)
    with closing(_db(model.root)) as db:
        return dict(context=ctx, judgments={a: _current(db, ctx, a) for a in ASPECTS})


def write(model, payload, actor):
    fields = {"snapshotId", "profileId", "traceId", "traceDigest", "aspect", "state", "reason", "version", "key"}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ValueError("Invalid judgment fields")
    ctx = context(model, payload["traceId"])
    if any(payload[k] != ctx[k] for k in ("snapshotId", "profileId", "traceDigest")):
        raise ValueError("Judgment basis changed")
    if ctx["reviewState"] != "approved" or not ctx["eligible"]:
        raise ValueError("Approve and resolve the trace separately first")
    aspect, state, reason, version, key = (payload[k] for k in ("aspect", "state", "reason", "version", "key"))
    if ctx.get("role") and aspect not in ROLE_ASPECTS[ctx["role"]]:
        raise ValueError("Aspect does not apply to registered role")
    if aspect == "oracle" and state == "MATCH" and not ctx["expectationDefined"]:
        raise ValueError("Expected value is unresolved")
    if (aspect not in ASPECTS or state not in SEMANTIC_STATES or type(version) is not int or version < 0
            or not isinstance(reason, str) or not reason.strip() or len(reason) > 2000
            or not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", key) or not actor):
        raise ValueError("Invalid judgment")
    digest = sha256(json.dumps([payload, actor], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with closing(_db(model.root)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            prior = db.execute("SELECT digest,body FROM scoped_judgment WHERE request_key=?", (key,)).fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("Idempotency key reused")
                db.execute("COMMIT")
                return json.loads(prior[1])
            if _current(db, ctx, aspect)["version"] != version:
                raise ValueError("Judgment version conflict")
            result = dict(payload, actor=actor, version=version+1, freshness="CURRENT",
                          at=datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO scoped_judgment VALUES (?,?,?,?,?,?,?)",
                       (ctx["profileId"], ctx["traceId"], aspect, version+1, key, digest, json.dumps(result, ensure_ascii=False)))
            db.execute("COMMIT")
            return result
        except BaseException:
            db.execute("ROLLBACK")
            raise
