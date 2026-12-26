"""Local, append-only human judgments for a resolved RTL trace and declared instance."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
import sqlite3
from hashlib import sha256

from security_confidentiality import check_relative_path
import reviews
import model_loader
from rtl_semantic_review import SEMANTIC_STATES

ASPECTS = ("scope", "guard", "effect", "exception", "priority", "timing", "width", "clock_reset")


def _db(root):
    name = ".sael-workbench/rtl-semantic.sqlite3"
    path = check_relative_path(root, name)
    for suffix in ("-journal", "-wal", "-shm"):
        check_relative_path(root, name + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.execute("""CREATE TABLE IF NOT EXISTS judgment (
        trace TEXT, instance TEXT, aspect TEXT, version INTEGER, request_key TEXT UNIQUE,
        request_digest TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(trace,instance,aspect,version))""")
    return db


def context(model, trace_id, instance):
    if not isinstance(instance, str) or not re.fullmatch(r"[A-Za-z_][\w$]*(?:\.[A-Za-z_][\w$]*(?:\[\d+\])?)*", instance) or len(instance) > 256:
        raise ValueError("Instance path is required")
    trace = model.records.get(trace_id)
    if (not trace or trace.get("kind") != "Trace" or trace.get("relation") != "implemented_by"
            or not reviews._eligible(model, trace)):
        raise ValueError("Resolved RTL trace required")
    req = model.records.get(trace["from"]["id"], {})
    artifact = model.records.get(trace["to"]["id"], {})
    if (req.get("kind") != "Requirement" or artifact.get("artifactKind") != "rtl"
            or model.profile not in trace.get("scope", [])
            or model.profile not in model_loader.profiles(req)
            or model.profile not in model_loader.profiles(artifact)):
        raise ValueError("Requirement to RTL trace required")
    info = reviews.describe(model, trace)
    anchors = [model.records[a["anchorId"]] for a in trace["anchors"]]
    rtl_anchors = [a for a in anchors if a.get("artifact") == artifact["id"]]
    if not rtl_anchors:
        raise ValueError("RTL anchor required")
    spec_anchors = [model.records[a] for a in req.get("sourceAnchors", []) if a in model.resolved]
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, traceId=trace_id,
                traceDigest=info["targetDigest"], linkState="LINKED" if info["reviewState"] == "approved" else "CANDIDATE",
                requirement=dict(id=req["id"], title=req["title"], statement=req["statement"],
                                 acceptance=req.get("acceptance", []),
                                 anchors=[dict(id=a["id"], artifactId=a["artifact"],
                                               hash=model.sources[a["artifact"]].hash, span=model.anchor_spans[a["id"]])
                                          for a in spec_anchors]),
                rtl=dict(artifactId=artifact["id"], path=artifact["path"], hash=model.sources[artifact["id"]].hash,
                         anchors=[dict(id=a["id"], span=model.anchor_spans[a["id"]]) for a in rtl_anchors]),
                instance=instance, instanceResolution="declared", aspects=list(ASPECTS))


def _current(db, ctx, aspect):
    row = db.execute("SELECT version,body FROM judgment WHERE trace=? AND instance=? AND aspect=? "
                     "ORDER BY version DESC LIMIT 1", (ctx["traceId"], ctx["instance"], aspect)).fetchone()
    if not row:
        return dict(version=0, state="UNKNOWN", freshness="NONE")
    body = json.loads(row[1])
    fresh = all(body.get(k) == ctx[k] for k in ("snapshotId", "profileId", "traceDigest"))
    return dict(body, version=row[0], freshness="CURRENT" if fresh else "STALE",
                state=body["state"] if fresh else "UNKNOWN")


def read(model, trace_id, instance):
    ctx = context(model, trace_id, instance)
    with closing(_db(model.root)) as db:
        return dict(context=ctx, judgments={a: _current(db, ctx, a) for a in ASPECTS})


def write(model, payload, actor):
    fields = {"snapshotId", "profileId", "traceId", "instance", "traceDigest", "aspect",
              "state", "reason", "version", "key"}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ValueError("Invalid judgment fields")
    ctx = context(model, payload["traceId"], payload["instance"])
    if any(payload[k] != ctx[k] for k in ("snapshotId", "profileId", "traceDigest")):
        raise ValueError("Judgment basis changed")
    if ctx["linkState"] != "LINKED":
        raise ValueError("Approve the trace separately before semantic judgment")
    aspect, state, reason, version, key = (payload[k] for k in ("aspect", "state", "reason", "version", "key"))
    if (aspect not in ASPECTS or state not in SEMANTIC_STATES or type(version) is not int or version < 0
            or not isinstance(reason, str) or not reason.strip() or len(reason) > 2000
            or not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", key)
            or not isinstance(actor, str) or not actor):
        raise ValueError("Invalid judgment")
    digest = sha256(json.dumps([payload, actor], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with closing(_db(model.root)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            prior = db.execute("SELECT request_digest,body FROM judgment WHERE request_key=?", (key,)).fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("Idempotency key reused")
                db.execute("COMMIT")
                return json.loads(prior[1])
            current = _current(db, ctx, aspect)
            if current["version"] != version:
                raise ValueError("Judgment version conflict")
            result = dict(payload, reason=reason.strip(), actor=actor, version=version + 1,
                          at=datetime.now(timezone.utc).isoformat(), freshness="CURRENT")
            db.execute("INSERT INTO judgment VALUES (?,?,?,?,?,?,?)",
                       (ctx["traceId"], ctx["instance"], aspect, version + 1, key, digest,
                        json.dumps(result, ensure_ascii=False)))
            db.execute("COMMIT")
            return result
        except BaseException:
            db.execute("ROLLBACK")
            raise
