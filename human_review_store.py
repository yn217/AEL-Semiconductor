"""Local, version-bound human decisions over published SEC-025 members."""
import json
import sqlite3
import time

import human_review as review
import coverage_dashboard as dashboard
import coverage_workbench as coverage
from ai_task_planner import digest
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path


def policy(root):
    path = check_relative_path(root, ".sael/human-review-policy.json")
    if not path.exists():
        raise ValueError("local human review policy is required")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data.get("revision"), str) or not isinstance(data.get("actors"), dict) or not isinstance(data.get("families"), dict):
        raise ValueError("invalid human review policy")
    return data, digest(data)


def store(root):
    path = check_relative_path(root, ".sael/coverage/human-reviews.sqlite3")
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, ".sael/coverage/human-reviews.sqlite3" + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS decisions(binding TEXT, metric TEXT, member TEXT, version INTEGER,
        key TEXT UNIQUE, body TEXT NOT NULL, at REAL, PRIMARY KEY(binding,metric,member,version));
      CREATE INDEX IF NOT EXISTS decision_member ON decisions(binding,metric,member,version);
    """)
    return db


def obligation(scope, sid, member, refs, flags, pol, pd, family):
    rule = pol["families"].get(family)
    if not isinstance(rule, dict) or rule.get("kind") not in review.KINDS or not rule.get("roles"):
        raise ValueError("review policy does not cover this metric")
    roles = rule["roles"]
    evidence = rule.get("evidence", [])
    count = rule.get("decisions", 1)
    if not isinstance(roles, list) or not isinstance(evidence, list) or type(count) is not int or count < 1:
        raise ValueError("invalid review rule")
    present = []
    if refs: present.append("SOURCE_REFS")
    present.extend(k.upper() for k, v in flags.items() if v)
    oid = digest([scope_binding(scope), sid, member, pd])
    return review.make_obligation(id=oid, target_id=member, target_revision=sid, review_kind=rule["kind"],
        scope=scope["coverageScopeId"], policy_revision=pol["revision"], required_roles=roles,
        required_evidence=tuple(evidence), evidence_present=tuple(present),
        expected_decisions=count, author=pol.get("targetAuthors", {}).get(member))


def replay(base, rows):
    from dataclasses import replace
    records = tuple(json.loads(body) for _, body in rows)
    if not records: return base
    last = records[-1]
    decisions = []
    for r in records:
        record = r["record"]
        if record["decision"] == "REOPEN":
            decisions = [dict(x, revoked=True) if x["decision"] == "APPROVE" else x for x in decisions]
        decisions.append(record)
    return replace(base, decisions=tuple(decisions), state=last["state"],
                   version=rows[-1][0], seen_keys=tuple(r["key"] for r in records))


def read_page(root, scope, sid, offset=0, limit=50):
    if offset < 0 or not 1 <= limit <= 100: raise ValueError("invalid review page")
    pol, pd = policy(root)
    snap, fresh = dashboard.selected(root, scope, sid)
    if snap["status"] != "PUBLISHED": raise ValueError("published metric required")
    src = dashboard.readonly(root, "metrics.sqlite3")
    db = store(root)
    try:
        rows = src.execute("""SELECT id,refs,processed,defined,approved,reachable,passed,decided,executed
            FROM members WHERE binding=? AND snapshot=? ORDER BY ordinal LIMIT ? OFFSET ?""",
            (scope_binding(scope), sid, limit+1, offset)).fetchall()
        out = []
        for mid, refs, *values in rows[:limit]:
            flags = dict(zip(("processed", "defined", "approved", "reachable", "passed", "decided", "executed"), values))
            base = obligation(scope, sid, mid, json.loads(refs), flags, pol, pd, snap["family"])
            history = db.execute("SELECT version,body FROM decisions WHERE binding=? AND metric=? AND member=? ORDER BY version",
                                 (scope_binding(scope), sid, base.id)).fetchall()
            o = replay(base, history)
            out.append(dict(id=o.id, target=mid, version=o.version, state=o.state,
                            missingEvidence=o.missing_evidence, roles=o.required_roles, refs=json.loads(refs)))
        return dict(items=out, fresh=fresh, policy=pol["revision"], nextOffset=offset+limit if len(rows)>limit else None)
    finally:
        src.close()
        db.close()


def decide(root, scope, sid, target, actor, decision, reason, version, key, preview=None, commit=False):
    if not isinstance(key, str) or not key or not isinstance(reason, str) or not reason.strip():
        raise ValueError("reason and idempotency key required")
    pol, pd = policy(root)
    roles = pol["actors"].get(actor)
    if not isinstance(roles, list) or not actor or actor.upper().startswith("AI"):
        raise ValueError("registered local human reviewer required")
    snap, fresh = dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED": raise ValueError("metric is stale or unpublished")
    src = dashboard.readonly(root, "metrics.sqlite3")
    try:
        row = src.execute("""SELECT refs,processed,defined,approved,reachable,passed,decided,executed FROM members
            WHERE binding=? AND snapshot=? AND id=?""", (scope_binding(scope), sid, target)).fetchone()
    finally:
        src.close()
    if not row: raise ValueError("review target unavailable")
    flags = dict(zip(("processed", "defined", "approved", "reachable", "passed", "decided", "executed"), row[1:]))
    base = obligation(scope, sid, target, json.loads(row[0]), flags, pol, pd, snap["family"])
    db = store(root)
    try:
        db.execute("BEGIN IMMEDIATE")
        history = db.execute("SELECT version,body FROM decisions WHERE binding=? AND metric=? AND member=? ORDER BY version",
                             (scope_binding(scope), sid, base.id)).fetchall()
        current = replay(base, history)
        token = digest([base.id, actor, decision, reason, version, key, pd])
        existing = db.execute("SELECT body FROM decisions WHERE key=?", (key,)).fetchone()
        if existing:
            if json.loads(existing[0]).get("preview") != token: raise ValueError("idempotency key reused")
            db.commit()
            return dict(applied=False, version=current.version, state=current.state)
        if commit and preview != token: raise ValueError("preview changed")
        if decision == "APPROVE" and not base.author:
            raise ValueError("target author must be identified before approval")
        updated, _ = review.apply_decision(current, dict(decision=decision, actor=actor, reason=reason),
            actor_roles=roles, idempotency_key=key, expected_version=version, now=time.time())
        if not commit:
            db.rollback()
            return dict(previewDigest=token, state=updated.state, version=updated.version)
        body = dict(key=key, preview=token, record=updated.decisions[-1], state=updated.state)
        db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?)",
                   (scope_binding(scope), sid, base.id, updated.version, key, json.dumps(body), time.time()))
        db.commit()
        return dict(applied=True, version=updated.version, state=updated.state)
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
