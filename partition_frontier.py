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
        row = db.execute("SELECT context,total,next,budget FROM frontier WHERE scope=? AND snapshot=?",
                         (scope, model.snapshot_id)).fetchone()
        if not row:
            raise Conflict("Frontier missing for this snapshot")
        context, total, registered, budget = row
        if page(model, dict(json.loads(context), start="0", limit=1))["scopeDigest"] != scope:
            raise Conflict("Frontier profile changed")
        if offset > int(registered):
            raise ValueError("Cursor exceeds registered targets")
        end = min(int(registered), offset + limit)
        rows = []
        for ordinal in range(offset, end):
            item = db.execute("SELECT target_key,payload,state FROM target WHERE scope=? AND ordinal=?",
                              (scope, str(ordinal))).fetchone()
            if not item:
                raise Conflict("Frontier target missing")
            rows.append(dict(targetKey=item[0], state=item[2], **json.loads(item[1])))
        return dict(scopeDigest=scope, total=total, registered=registered, budget=budget,
                    rows=rows, next=str(end) if end < int(registered) else None)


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
                    enumerationComplete=position == total, state="enumerated" if position == total else
                    "budget_stopped" if position >= saved_budget else "partial",
                    evaluationComplete=False, reviewComplete=False)
