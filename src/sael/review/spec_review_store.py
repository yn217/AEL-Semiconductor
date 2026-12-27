"""Snapshot-bound human review of registered specification requirements."""
from contextlib import closing
import json
import sqlite3

from sael.review import spec_review_decision as decisions
from sael.source.model_loader import profiles
from sael.integration.security_confidentiality import check_relative_path


def database(model):
    path = check_relative_path(model.root, ".sael-workbench/spec-review.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS decisions (id TEXT, version INTEGER, request_key TEXT UNIQUE, digest TEXT, body TEXT, PRIMARY KEY(id,version))")
    return db


def obligation(model, target, kind):
    record = model.records.get(target, {})
    if record.get("kind") != "Requirement" or model.profile not in profiles(record):
        raise ValueError("Active requirement required")
    anchors = [a for a in record.get("sourceAnchors", ()) if a in model.resolved]
    digest = decisions.digest([record, [(a, model.anchor_spans.get(a)) for a in anchors]])
    return decisions.make_obligation(target, digest, model.snapshot_id, model.profile, model.profile,
                                     kind, anchors or ["unresolved"])


def latest(db, ob):
    row = db.execute("SELECT body FROM decisions WHERE id=? ORDER BY version DESC LIMIT 1", (ob["id"],)).fetchone()
    return json.loads(row[0]) if row else ob


def page(model, kind, offset=0):
    if kind not in decisions.REVIEW_KINDS or type(offset) is not int or offset < 0:
        raise ValueError("Invalid review page")
    records = [r for r in model.by_kind.get("Requirement", ()) if model.profile in profiles(r)]
    with closing(database(model)) as db:
        items = []
        for record in records[offset:offset + 50]:
            ob = latest(db, obligation(model, record["id"], kind))
            items.append(dict(obligation=ob, title=record.get("title"), statement=record.get("statement"),
                              anchors=[dict(id=a, span=model.anchor_spans[a],
                                            artifact=model.records[a].get("artifact"),
                                            hash=getattr(model.sources.get(model.records[a].get("artifact")), "hash", None))
                                       for a in ob["expectedBasis"] if a in model.anchor_spans]))
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, kinds=decisions.REVIEW_KINDS,
                total=len(records), items=items, next=offset+50 if offset+50 < len(records) else None)


def write(model, payload, actor):
    required = {"snapshotId", "profileId", "targetId", "targetDigest", "kind", "version", "action",
                "reason", "approvedScope", "key", "confirmed"}
    if not isinstance(payload, dict) or set(payload) != required or payload["confirmed"] is not True:
        raise ValueError("Explicit confirmation required")
    if (payload["snapshotId"], payload["profileId"]) != (model.snapshot_id, model.profile):
        raise ValueError("Snapshot changed")
    if not isinstance(payload["reason"], str) or len(payload["reason"]) > 2000:
        raise ValueError("Invalid reason")
    if payload["action"] == "approve" and payload["approvedScope"] != [payload["kind"]]:
        raise ValueError("Explicit review scope required")
    if type(payload["version"]) is not int or payload["version"] < 0:
        raise ValueError("Invalid version")
    if not isinstance(payload["key"], str) or not 16 <= len(payload["key"]) <= 128:
        raise ValueError("Invalid request key")
    ob = obligation(model, payload["targetId"], payload["kind"])
    if payload["action"] == "approve" and not any(a in model.anchor_spans for a in ob["expectedBasis"]):
        raise ValueError("Resolved source basis required")
    fingerprint = decisions.digest([payload, actor])
    with closing(database(model)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            prior = db.execute("SELECT digest,body FROM decisions WHERE request_key=?", (payload["key"],)).fetchone()
            if prior:
                if prior[0] != fingerprint:
                    raise ValueError("Request key conflict")
                db.execute("COMMIT")
                return json.loads(prior[1])
            current = latest(db, ob)
            updated = decisions.decide(current, payload["action"], expected_version=payload["version"],
                current_digest=ob["targetDigest"], approved_scope=payload["approvedScope"], reason=payload["reason"])
            if payload["targetDigest"] != ob["targetDigest"]:
                raise ValueError("Target changed")
            updated["reviewer"] = actor
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?)",
                       (ob["id"], updated["version"], payload["key"], fingerprint, json.dumps(updated, ensure_ascii=False)))
            db.execute("COMMIT")
            return updated
        except BaseException:
            db.execute("ROLLBACK")
            raise
