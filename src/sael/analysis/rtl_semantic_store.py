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
    db.executescript("""
      CREATE TABLE IF NOT EXISTS judgment (
        trace TEXT, instance TEXT, aspect TEXT, version INTEGER, request_key TEXT UNIQUE,
        request_digest TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(trace,instance,aspect,version));
      CREATE TABLE IF NOT EXISTS scoped_judgment (
        profile TEXT NOT NULL, trace TEXT NOT NULL, instance TEXT NOT NULL, aspect TEXT NOT NULL,
        version INTEGER NOT NULL, request_key TEXT UNIQUE, request_digest TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(profile,trace,instance,aspect,version));
    """)
    if db.execute("PRAGMA user_version").fetchone()[0] < 1:
        try:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] < 1:
                for row in db.execute("SELECT trace,instance,aspect,version,request_key,request_digest,body FROM judgment"):
                    profile = json.loads(row[6]).get("profileId")
                    if isinstance(profile, str) and profile:
                        db.execute("INSERT OR IGNORE INTO scoped_judgment VALUES (?,?,?,?,?,?,?,?)", (profile, *row))
                db.execute("PRAGMA user_version=1")
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            db.close()
            raise
    return db


def instance_evidence(model, artifact_id, instance):
    """Reuse explicit Component path checks. Never infer a path from a signal name."""
    with model._rtl_instance_lock:
        index = model._rtl_instances
        if index is None:
            index = {}
            for component in model.by_kind.get("Component", ()):
                if model.profile not in model_loader.profiles(component):
                    continue
                ext = component.get("extensions", {}).get("semiconductor", {})
                top, path = ext.get("rtlTopModule"), ext.get("rtlInstancePath")
                artifact = ext.get("rtlArtifactId")
                if not isinstance(top, str) or not isinstance(path, list) or not all(isinstance(p, str) for p in path) or not artifact:
                    continue
                name = ".".join([top, *path])
                index.setdefault((artifact, name), []).append(component["id"])
            model._rtl_instances = index
    ids = index.get((artifact_id, instance), ())
    if len(ids) != 1:
        return dict(status="UNKNOWN", reason="ambiguous" if ids else "no explicit Component path")
    component_id = ids[0]
    component = model.records[component_id]
    ext = component["extensions"]["semiconductor"]
    check = model.typed_components.get(component_id, {}).get("instanceCheck")
    if not check or check.get("status") == "unsupported":
        return dict(status="UNKNOWN", componentId=component_id, reason="path check unavailable")
    status = ("PATH_RESOLVED" if check.get("status") == "matched" and check.get("module") == ext.get("rtlModule")
              else "MISMATCH")
    return dict(status=status, componentId=component_id, module=ext.get("rtlModule"),
                topModule=ext.get("rtlTopModule"), parameters=check.get("parameters"),
                ports=check.get("ports"), reason="named-port and parameter path check")


def trace_candidates(model):
    """Map checked instance paths to traces without scanning components per trace."""
    if hasattr(model, "_rtl_trace_candidates"):
        return model._rtl_trace_candidates
    by_artifact = {}
    for component in model.by_kind.get("Component", ()):
        if model.profile not in model_loader.profiles(component):
            continue
        ext = component.get("extensions", {}).get("semiconductor", {})
        top, path, artifact = ext.get("rtlTopModule"), ext.get("rtlInstancePath"), ext.get("rtlArtifactId")
        if (not isinstance(top, str) or not isinstance(path, list)
                or not all(isinstance(part, str) for part in path) or not artifact):
            continue
        name = ".".join([top, *path])
        by_artifact.setdefault(artifact, set()).add(name)
    resolved = {}
    for artifact, names in by_artifact.items():
        resolved[artifact] = tuple(name for name in sorted(names)
                                   if instance_evidence(model, artifact, name)["status"] == "PATH_RESOLVED")
    mapping, complete = {}, True
    for trace in model.by_kind.get("Trace", ()):
        if (trace.get("relation") != "implemented_by" or model.profile not in trace.get("scope", [])
                or not reviews._eligible(model, trace)):
            continue
        names = resolved.get(trace["to"]["id"], ())
        if not names:
            complete = False
        for name in names:
            mapping.setdefault(name, []).append(trace["id"])
    result = {name: sorted(ids) for name, ids in mapping.items()} if complete else None
    # The index depends only on this immutable snapshot's declared components and traces.
    model._rtl_trace_candidates = result
    return result


def requirement_execution(model, requirement_id, link_state):
    """Return current requirement-level evidence without attributing it to an RTL aspect."""
    if link_state != "LINKED":
        return None
    audit = getattr(model, "execution_audit", {}).get(requirement_id)
    state = getattr(model, "execution", {}).get(requirement_id)
    if not audit or state not in ("pass", "fail", "incomplete", "inconclusive", "stale", "not_run"):
        return None
    return dict(scope="requirement", requirementId=requirement_id, state=state, audit=audit)


def execution_page(model, trace_id, instance, index, offset=0):
    """Expose checkpoint evidence for the linked requirement, never an RTL aspect verdict."""
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid execution page")
    ctx = context(model, trace_id, instance)
    execution = ctx["requirementExecution"]
    if not execution:
        return dict(available=False, items=[], next=None)
    keys = getattr(model, "execution_keys", {}).get(execution["requirementId"], ())
    items = []
    for pattern, checkpoint in keys[offset:offset + 10]:
        page = index.page(pattern, checkpoint, size=3)
        records = [{k: row.get(k) for k in ("runId", "recordId", "freshness", "provenance", "status",
                    "commandCheck", "artifactId", "span", "resultAudit")} for row in page["items"]]
        items.append(dict(patternId=pattern, checkpointId=checkpoint, state=page["state"],
                          auditState=page["auditState"], recordCount=page["total"], records=records))
    return dict(available=True, scope="requirement", requirementId=execution["requirementId"],
                total=len(keys), items=items, next=offset + 10 if offset + 10 < len(keys) else None)


def execution_records(model, trace_id, instance, index, pattern, checkpoint, offset=0):
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid execution offset")
    ctx = context(model, trace_id, instance)
    execution = ctx["requirementExecution"]
    keys = getattr(model, "execution_keys", {}).get(execution["requirementId"], ()) if execution else ()
    if (pattern, checkpoint) not in keys:
        raise ValueError("Checkpoint outside linked requirement")
    page = index.page(pattern, checkpoint, start=offset, size=20)
    records = [{k: row.get(k) for k in ("runId", "recordId", "freshness", "provenance", "status",
                "commandCheck", "artifactId", "span", "resultAudit", "reason")} for row in page["items"]]
    return dict(items=records, total=page["total"],
                next=offset + 20 if offset + 20 < page["total"] else None)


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
    link_state = {"approved": "LINKED", "stale": "STALE"}.get(info["reviewState"], "CANDIDATE")
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, traceId=trace_id,
                traceDigest=info["targetDigest"], linkState=link_state, linkReviewState=info["reviewState"],
                requirementExecution=requirement_execution(model, req["id"], link_state),
                requirement=dict(id=req["id"], title=req["title"], statement=req["statement"],
                                 selectedFieldId=trace["from"].get("fieldId"),
                                 applicability=req.get("applicability"),
                                 acceptance=req.get("acceptance", []),
                                 anchors=[dict(id=a["id"], artifactId=a["artifact"],
                                               hash=model.sources[a["artifact"]].hash, span=model.anchor_spans[a["id"]])
                                          for a in spec_anchors]),
                rtl=dict(artifactId=artifact["id"], path=artifact["path"], hash=model.sources[artifact["id"]].hash,
                         anchors=[dict(id=a["id"], span=model.anchor_spans[a["id"]]) for a in rtl_anchors]),
                instance=instance, instanceEvidence=instance_evidence(model, artifact["id"], instance),
                aspects=list(ASPECTS))


def _current(db, ctx, aspect):
    row = db.execute("SELECT version,body FROM scoped_judgment WHERE profile=? AND trace=? AND instance=? AND aspect=? "
                     "ORDER BY version DESC LIMIT 1", (ctx["profileId"], ctx["traceId"], ctx["instance"], aspect)).fetchone()
    if not row:
        return dict(version=0, state="UNKNOWN", freshness="NONE")
    body = json.loads(row[1])
    fresh = ctx["linkState"] == "LINKED" and all(body.get(k) == ctx[k] for k in ("snapshotId", "profileId", "traceDigest"))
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
    if state == "MATCH" and ctx["instanceEvidence"]["status"] != "PATH_RESOLVED":
        raise ValueError("Resolve the declared instance path before recording MATCH")
    digest = sha256(json.dumps([payload, actor], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with closing(_db(model.root)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            prior = db.execute("SELECT request_digest,body FROM scoped_judgment WHERE request_key=?", (key,)).fetchone()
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
            db.execute("INSERT INTO scoped_judgment VALUES (?,?,?,?,?,?,?,?)",
                       (ctx["profileId"], ctx["traceId"], ctx["instance"], aspect, version + 1, key, digest,
                        json.dumps(result, ensure_ascii=False)))
            db.execute("COMMIT")
            return result
        except BaseException:
            db.execute("ROLLBACK")
            raise
