"""Local review of M2 preview rules. Never approves canonical records."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3

import decision_drafts
import source_completeness
from source_index import Changed
from model_loader import safe_path


class RuleReviewConflict(ValueError):
    pass


def context(model, draft=0):
    if draft:
        candidate = decision_drafts.load(model)
        if candidate["revision"] != draft or candidate.get("stale"):
            raise RuleReviewConflict("Decision draft changed")
        table = candidate["table"]
        raw = json.dumps(table, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        return table, sha256(raw).hexdigest()
    return decision_drafts.base(model)


def path(root):
    for suffix in ("", "-journal", "-wal", "-shm"):
        safe_path(root, ".sael-workbench/decision-rule-reviews.sqlite" + suffix)
    return safe_path(root, ".sael-workbench/decision-rule-reviews.sqlite")


def scope(model, draft=0):
    table, digest = context(model, draft)
    return table, (model.profile, model.snapshot_id, table["id"], digest)


def current(model, key):
    file = path(model.root)
    if not file.exists():
        return {}
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone():
            return {}
        rows = db.execute("""SELECT rule_id, revision, payload FROM (
            SELECT rule_id, revision, payload, ROW_NUMBER() OVER
            (PARTITION BY rule_id ORDER BY revision DESC) AS n FROM review
            WHERE profile=? AND snapshot=? AND table_id=? AND digest=?) WHERE n=1""", key)
        return {rule: dict(json.loads(payload), revision=revision) for rule, revision, payload in rows}


def view(model, draft, rule_id, excerpts=False):
    table, key = scope(model, draft)
    rule = next((r for r in table["rules"] if r["id"] == rule_id), None)
    if not rule:
        raise ValueError("Unknown decision rule")
    review = current(model, key).get(rule_id)
    anchors = {}
    refs = set(rule["sourceAnchorRefs"] + rule["priorityAnchorRefs"])
    refs.update(a for value in rule["expectations"].values() for a in value["sourceAnchorRefs"])
    for a in sorted(refs):
        record = model.records.get(a, {})
        if record.get("kind") == "Anchor" and a in model.resolved and a in model.anchor_spans:
            anchors[a] = dict(artifact=record["artifact"], span=model.anchor_spans[a])
            if excerpts and len(anchors) <= 12:
                try:
                    s = model.sources[record["artifact"]]
                    span = model.anchor_spans[a]
                    anchors[a]["excerpt"] = s.range_text(span["startLine"], span["startColumn"],
                        span["endLine"], span["endColumn"], 1024)
                except (KeyError, OSError, ValueError, Changed):
                    anchors[a]["excerptUnavailable"] = True
    return dict(snapshotId=model.snapshot_id, profileId=model.profile,
                projectId=getattr(model, 'config', {}).get('projectId'), previewDigest=key[-1],
                draftRevision=draft, rule=rule, review=review, anchors=anchors,
                unresolved=sorted(refs - anchors.keys()))


def submit(model, body):
    required = {"snapshotId", "previewDigest", "draftRevision", "ruleId", "revision",
                "decision", "reviewer", "reason"}
    if set(body) != required:
        raise ValueError("Invalid rule review fields")
    if (type(body["draftRevision"]) is not int or body["draftRevision"] < 0
            or type(body["revision"]) is not int or body["revision"] < 0
            or body["decision"] not in ("approved", "rejected")
            or any(not isinstance(body[k], str) or not 1 <= len(body[k].strip()) <= limit
                   for k, limit in (("reviewer", 100), ("reason", 2000)))):
        raise ValueError("Invalid rule review")
    ctx = view(model, body["draftRevision"], body["ruleId"])
    if (body["snapshotId"], body["previewDigest"]) != (ctx["snapshotId"], ctx["previewDigest"]):
        raise RuleReviewConflict("Decision preview changed")
    rule = ctx["rule"]
    if body["decision"] == "approved" and (ctx["unresolved"] or not rule["sourceAnchorRefs"]
            or any(not v["sourceAnchorRefs"] for v in rule["expectations"].values())):
        raise ValueError("Resolved rule and expectation anchors are required")
    if body["decision"] == "approved" and (
            not source_completeness.anchor_basis(model, rule["sourceAnchorRefs"])["approvable"]
            or any(not source_completeness.anchor_basis(model, v["sourceAnchorRefs"])["approvable"]
                   for v in rule["expectations"].values())):
        raise ValueError("Specification basis is required for rule and expectation approval")
    _, key = scope(model, body["draftRevision"])
    if key[-1] != ctx["previewDigest"]:
        raise RuleReviewConflict("Decision preview changed")
    file = path(model.root)
    file.parent.mkdir(exist_ok=True)
    path(model.root)
    with closing(sqlite3.connect(file, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS review (
            profile TEXT, snapshot TEXT, table_id TEXT, digest TEXT, rule_id TEXT,
            revision INTEGER, payload TEXT NOT NULL,
            PRIMARY KEY(profile,snapshot,table_id,digest,rule_id,revision))""")
        revision = db.execute("""SELECT COALESCE(MAX(revision),0) FROM review
            WHERE profile=? AND snapshot=? AND table_id=? AND digest=? AND rule_id=?""",
            (*key, body["ruleId"])).fetchone()[0]
        if revision != body["revision"]:
            raise RuleReviewConflict("Rule review revision changed")
        result = dict(decision=body["decision"], reviewer=body["reviewer"].strip(),
                      reason=body["reason"].strip(), revision=revision+1,
                      createdAt=datetime.now(timezone.utc).isoformat())
        db.execute("INSERT INTO review VALUES (?,?,?,?,?,?,?)",
                   (*key, body["ruleId"], revision+1, json.dumps(result, ensure_ascii=False)))
    return result
