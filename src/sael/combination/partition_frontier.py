"""Local resumable enumeration of approved partition products.

Registered targets remain queued for evaluation. Enumeration never implies
specification coverage or verification success.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
import sqlite3

from integer_partitions import digest
from model_loader import safe_path
from partition_space import page
from plan_assessments import Conflict


def _path(root):
    for suffix in ("", "-journal", "-wal", "-shm"):
        safe_path(root, ".sael-workbench/partition-frontier.sqlite" + suffix)
    return safe_path(root, ".sael-workbench/partition-frontier.sqlite")


def _number(value):
    if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]{0,255}", value):
        raise ValueError("Expected canonical decimal")
    return int(value)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _journal(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assessment'").fetchone())


def _summary(db, scope, registered, total):
    counts = dict(queued=registered, proposed=0, approved=0, rejected=0, needs_input=0)
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tally'").fetchone():
        for state, count in db.execute("SELECT state,count FROM tally WHERE scope=?", (scope,)):
            counts[state] = count
            counts["queued"] -= count
    enumerated = registered == total
    return dict(counts=counts, enumerationComplete=enumerated,
                evaluationComplete=enumerated and counts["proposed"] + counts["approved"] == total,
                reviewComplete=enumerated and counts["approved"] == total)


def _latest(db, scope, ordinal):
    row = db.execute("SELECT revision,payload FROM assessment WHERE scope=? AND ordinal=? "
                     "ORDER BY revision DESC LIMIT 1", (scope, ordinal)).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, None)


def _context(db, model, scope):
    if not isinstance(scope, str) or not re.fullmatch(r"[a-f0-9]{64}", scope):
        raise ValueError("Invalid frontier scope")
    row = db.execute("SELECT context,total,next,budget FROM frontier WHERE scope=? AND snapshot=?",
                     (scope, model.snapshot_id)).fetchone()
    if not row:
        raise Conflict("Frontier missing for this snapshot")
    context, total, registered, budget = row
    context = json.loads(context)
    expected = digest([model.snapshot_id, model.profile, context["requirementId"], context["acceptanceId"],
                       context["viewpoint"], context["scopeDigests"]])
    if expected != scope:
        raise Conflict("Frontier profile changed")
    return context, total, registered, budget


def targets(model, scope, start, limit):
    if not isinstance(scope, str) or not re.fullmatch(r"[a-f0-9]{64}", scope):
        raise ValueError("Invalid frontier scope")
    offset = _number(start)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid page size")
    path = _path(model.root)
    if not path.exists():
        raise Conflict("Frontier missing")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        # Keep the cursor, targets, latest assessments and tally on one read snapshot.
        db.execute("BEGIN")
        context, total, registered, budget = _context(db, model, scope)
        if offset > int(registered):
            raise ValueError("Cursor exceeds registered targets")
        end = min(int(registered), offset + limit)
        rows, has_journal = [], _journal(db)
        ordinals = [str(n) for n in range(offset, end)]
        if ordinals:
            placeholders = ",".join("?" for _ in ordinals)
            if has_journal:
                query = ("SELECT t.ordinal,t.target_key,t.payload,t.state,a.revision,a.payload "
                         "FROM target t LEFT JOIN assessment a ON a.scope=t.scope AND a.ordinal=t.ordinal "
                         "AND a.revision=(SELECT revision FROM assessment WHERE scope=t.scope "
                         "AND ordinal=t.ordinal ORDER BY revision DESC LIMIT 1) "
                         f"WHERE t.scope=? AND t.ordinal IN ({placeholders})")
            else:
                query = ("SELECT ordinal,target_key,payload,state,NULL,NULL FROM target "
                         f"WHERE scope=? AND ordinal IN ({placeholders})")
            found = {item[0]: item[1:] for item in db.execute(query, (scope, *ordinals))}
            for ordinal in ordinals:
                if ordinal not in found:
                    raise Conflict("Frontier target missing")
                key, payload, state, revision, assessment = found[ordinal]
                assessment = json.loads(assessment) if assessment else None
                rows.append(dict(targetKey=key, state=assessment["state"] if assessment else state,
                                 revision=revision or 0, assessment=assessment, **json.loads(payload)))
        return dict(scopeDigest=scope, total=total, registered=registered, budget=budget,
                    rows=rows, next=str(end) if end < int(registered) else None,
                    **_summary(db, scope, int(registered), int(total)))


def assess(model, body):
    common = {"snapshotId", "scopeDigest", "ordinal", "revision", "action", "actor", "reason"}
    action = body.get("action")
    extra = {"expected", "sourceAnchorRefs"} if action == "propose" else {"decision"} if action == "review" else set()
    if action not in ("propose", "needs_input", "review") or set(body) != common | extra:
        raise ValueError("Invalid target assessment")
    if body["snapshotId"] != model.snapshot_id:
        raise Conflict("Snapshot changed")
    ordinal = _number(body["ordinal"])
    if (type(body["revision"]) is not int or body["revision"] < 0 or
            any(not isinstance(body[k], str) or not 1 <= len(body[k].strip()) <= n
                for k, n in (("actor", 100), ("reason", 2000)))):
        raise ValueError("Invalid revision, actor or reason")
    path = _path(model.root)
    if not path.exists():
        raise Conflict("Frontier missing")
    scope = body["scopeDigest"]
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        context, _, registered, _ = _context(db, model, scope)
        if ordinal >= int(registered):
            raise Conflict("Target not registered")
        target = db.execute("SELECT target_key FROM target WHERE scope=? AND ordinal=?",
                            (scope, str(ordinal))).fetchone()
        if not target:
            raise Conflict("Target missing")
        db.execute("CREATE TABLE IF NOT EXISTS assessment (scope TEXT, ordinal TEXT, revision INTEGER, "
                   "payload TEXT NOT NULL, PRIMARY KEY(scope,ordinal,revision))")
        db.execute("CREATE TABLE IF NOT EXISTS tally (scope TEXT, state TEXT, count INTEGER NOT NULL, "
                   "PRIMARY KEY(scope,state))")
        revision, previous = _latest(db, scope, str(ordinal))
        if revision != body["revision"]:
            raise Conflict("Target assessment revision changed")
        actor, reason = body["actor"].strip(), body["reason"].strip()
        if action == "review":
            if not previous or previous["state"] != "proposed":
                raise Conflict("A proposal is required")
            if actor.casefold() == previous["actor"].casefold():
                raise ValueError("A different reviewer is required")
            if body["decision"] not in ("approved", "rejected"):
                raise ValueError("Invalid review decision")
            result = dict(previous, state=body["decision"], reviewer=actor, reviewReason=reason)
        elif action == "propose":
            expected, refs = body["expected"], body["sourceAnchorRefs"]
            req = model.records[context["requirementId"]]
            allowed = {anchor for anchor in req["sourceAnchors"] if anchor in model.resolved}
            if (not isinstance(expected, str) or not 1 <= len(expected.strip()) <= 4000 or
                    not isinstance(refs, list) or not refs or
                    any(not isinstance(r, str) or r not in allowed for r in refs) or len(set(refs)) != len(refs)):
                raise ValueError("Expected behavior and resolved specification anchors are required")
            result = dict(state="proposed", expected=expected.strip(), sourceAnchorRefs=refs, actor=actor, reason=reason)
        else:
            result = dict(state="needs_input", actor=actor, reason=reason)
        result.update(revision=revision + 1, targetKey=target[0], createdAt=_now())
        db.execute("INSERT INTO assessment VALUES (?,?,?,?)", (scope, str(ordinal), revision + 1,
                   json.dumps(result, ensure_ascii=False, sort_keys=True)))
        old_state = previous["state"] if previous else "queued"
        if old_state != "queued":
            db.execute("UPDATE tally SET count=count-1 WHERE scope=? AND state=?", (scope, old_state))
        db.execute("INSERT INTO tally VALUES (?,?,1) ON CONFLICT(scope,state) DO UPDATE SET count=count+1",
                   (scope, result["state"]))
    return result


def update(model, body, *, fail_after_items=False):
    common = {"snapshotId", "requirementId", "acceptanceId", "viewpoint", "scopeDigests", "action"}
    action = body.get("action")
    extra = {"budget"} if action == "open" else {"expectedNext", "limit", "budget"}
    if action not in ("open", "advance") or set(body) != common | extra:
        raise ValueError("Invalid frontier request")
    if body["snapshotId"] != model.snapshot_id:
        raise Conflict("Snapshot changed")
    budget = _number(body["budget"])
    if budget < 1:
        raise ValueError("Budget must be positive")
    limit = body.get("limit", 1)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid page size")
    context = {k: body[k] for k in common if k != "action"}
    # Validate approved inputs even when opening an existing frontier.
    first = page(model, dict(context, start="0", limit=1))
    scope, total = first["scopeDigest"], _number(first["total"])
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS frontier (scope TEXT PRIMARY KEY, snapshot TEXT NOT NULL, "
                   "context TEXT NOT NULL, total TEXT NOT NULL, next TEXT NOT NULL, budget TEXT NOT NULL, updated TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS target (scope TEXT, ordinal TEXT, target_key TEXT UNIQUE, "
                   "payload TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(scope,ordinal))")
        row = db.execute("SELECT total,next,budget FROM frontier WHERE scope=?", (scope,)).fetchone()
        if row is None:
            if action != "open":
                raise Conflict("Frontier missing")
            db.execute("INSERT INTO frontier VALUES (?,?,?,?,?,?,?)",
                       (scope, model.snapshot_id, json.dumps(context, sort_keys=True), str(total), "0", str(budget), _now()))
            position, saved_budget = 0, budget
        else:
            if int(row[0]) != total:
                raise Conflict("Frontier scope changed")
            position, saved_budget = int(row[1]), int(row[2])
        if action == "advance":
            if _number(body["expectedNext"]) != position:
                raise Conflict("Frontier cursor changed")
            if budget < saved_budget or budget < position:
                raise ValueError("Budget cannot decrease")
            saved_budget = budget
            size = min(limit, max(0, min(total, saved_budget) - position))
            if size:
                batch = page(model, dict(context, start=str(position), limit=size))
                for item in batch["rows"]:
                    target_key = digest([scope, item["ordinal"]])
                    db.execute("INSERT INTO target VALUES (?,?,?,?,?)",
                               (scope, item["ordinal"], target_key, json.dumps(item, sort_keys=True), "queued"))
                if fail_after_items:
                    raise RuntimeError("Injected transaction failure")
                position += size
            db.execute("UPDATE frontier SET next=?,budget=?,updated=? WHERE scope=?",
                       (str(position), str(saved_budget), _now(), scope))
        return dict(scopeDigest=scope, total=str(total), next=str(position), budget=str(saved_budget),
                    state="enumerated" if position == total else "budget_stopped" if position >= saved_budget else "partial",
                    **_summary(db, scope, position, total))
