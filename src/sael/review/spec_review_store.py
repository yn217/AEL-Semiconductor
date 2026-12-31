"""Snapshot-bound human review of registered specification requirements."""
from contextlib import closing
import json
import sqlite3
import time
import uuid
from collections import OrderedDict
from concurrent.futures import Future
from threading import Lock

_base_cache_lock = Lock()
_base_builds = {}

from sael.review import spec_review_decision as decisions
from sael.source.model_loader import profiles
from sael.source.source_completeness import anchor_basis
from sael.integration.security_confidentiality import check_relative_path


def database(model):
    path = check_relative_path(model.root, ".sael-workbench/spec-review.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS decisions (id TEXT, version INTEGER, request_key TEXT UNIQUE, digest TEXT, body TEXT, PRIMARY KEY(id,version))")
    db.execute("""CREATE INDEX IF NOT EXISTS decisions_target ON decisions (
        json_extract(body,'$.targetId'), json_extract(body,'$.profileId'),
        json_extract(body,'$.reviewKind'), json_extract(body,'$.scope'))""")
    db.execute("""CREATE INDEX IF NOT EXISTS decisions_queue_scope ON decisions (
        json_extract(body,'$.profileId'), json_extract(body,'$.reviewKind'), json_extract(body,'$.scope'))""")
    db.execute("CREATE TABLE IF NOT EXISTS review_queues (id TEXT PRIMARY KEY, created REAL, binding TEXT, members TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS review_queue_summaries (id TEXT PRIMARY KEY, body TEXT)")
    return db


def obligation(model, target, kind):
    record = model.records.get(target, {})
    if record.get("kind") != "Requirement" or model.profile not in profiles(record):
        raise ValueError("Active requirement required")
    # Preserve unresolved references in the review basis. Dropping them would
    # allow a partially resolved requirement to appear fully supported.
    anchors = list(record.get("sourceAnchors", ()))
    digest = decisions.digest([record, [(a, model.anchor_spans.get(a)) for a in anchors]])
    priority = record.get("priority")
    return decisions.make_obligation(target, digest, model.snapshot_id, model.profile, model.profile,
                                     kind, anchors or ["unresolved"],
                                     priority=priority if priority in decisions.PRIORITIES else "P2")


def latest(db, ob):
    row = db.execute("SELECT body FROM decisions WHERE id=? ORDER BY version DESC LIMIT 1", (ob["id"],)).fetchone()
    if row:
        return json.loads(row[0])
    # A previous snapshot's approval is evidence for re-review, never a current approval.
    prior = db.execute("""SELECT body FROM decisions
        WHERE json_extract(body,'$.targetId')=? AND json_extract(body,'$.profileId')=?
          AND json_extract(body,'$.reviewKind')=? AND json_extract(body,'$.scope')=?
        ORDER BY rowid DESC LIMIT 1""",
        (ob["targetId"], ob["profileId"], ob["reviewKind"], ob["scope"])).fetchone()
    if prior:
        previous = json.loads(prior[0])
        if previous["state"] == "approved":
            return dict(ob, state="expired", previousObligationId=previous["id"],
                        previousSnapshotId=previous["snapshotId"])
    return ob


def latest_many(db, obligations):
    """Resolve a queue with one indexed query for its profile and review kind."""
    if not obligations:
        return []
    first = obligations[0]
    targets = json.dumps([ob["targetId"] for ob in obligations])
    rows = db.execute("""SELECT d.rowid, d.body FROM decisions d
        JOIN (SELECT id, MAX(version) AS version FROM decisions
              WHERE json_extract(body,'$.profileId')=? AND json_extract(body,'$.reviewKind')=?
                AND json_extract(body,'$.scope')=?
                AND json_extract(body,'$.targetId') IN (SELECT value FROM json_each(?)) GROUP BY id) latest
          ON d.id=latest.id AND d.version=latest.version ORDER BY d.rowid""",
        (first["profileId"], first["reviewKind"], first["scope"], targets)).fetchall()
    by_id, by_target = {}, {}
    for _, body in rows:
        decision = json.loads(body)
        by_id[decision["id"]] = decision
        by_target[decision["targetId"]] = decision
    result = []
    for ob in obligations:
        current = by_id.get(ob["id"])
        previous = by_target.get(ob["targetId"])
        if current:
            result.append(current)
        elif previous and previous["state"] == "approved":
            result.append(dict(ob, state="expired", previousObligationId=previous["id"],
                               previousSnapshotId=previous["snapshotId"]))
        else:
            result.append(ob)
    return result


def source_order(model, record):
    positions = []
    for anchor in record.get("sourceAnchors", ()):
        span = model.anchor_spans.get(anchor)
        if span:
            artifact = model.records[anchor].get("artifact", "")
            path = model.records.get(artifact, {}).get("path") or artifact
            positions.append((path, span["startLine"], span["startColumn"]))
    return (not bool(positions), min(positions) if positions else ("", 0, 0), record["id"])


def base_queue(model, kind):
    """Cache immutable snapshot-derived obligations; decisions remain live in SQLite."""
    key = (model.snapshot_id, model.profile, kind)
    build_key = (id(model), key)
    with _base_cache_lock:
        cache = getattr(model, "_spec_review_bases", None)
        if cache is None:
            cache = model._spec_review_bases = OrderedDict()
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
        pending = _base_builds.get(build_key)
        owner = pending is None
        if owner:
            pending = _base_builds[build_key] = Future()
    if not owner:
        return pending.result()
    try:
        records = sorted((r for r in model.by_kind.get("Requirement", ()) if model.profile in profiles(r)),
                         key=lambda r: source_order(model, r))
        obligations = [obligation(model, record["id"], kind) for record in records]
        result = (records, obligations, {ob["id"]: (r, ob) for r, ob in zip(records, obligations)})
        with _base_cache_lock:
            cache[key] = result
            cache.move_to_end(key)
            while len(cache) > 2:
                cache.popitem(last=False)
            pending.set_result(result)
            _base_builds.pop(build_key, None)
        return result
    except BaseException as exc:
        with _base_cache_lock:
            pending.set_exception(exc)
            _base_builds.pop(build_key, None)
        raise


def page(model, kind, offset=0, *, order="source", state="all", priority="all", queue_id=None):
    if kind not in decisions.REVIEW_KINDS or type(offset) is not int or offset < 0:
        raise ValueError("Invalid review page")
    if order not in ("source", "priority") or state not in ("all", *decisions.STATES) or priority not in ("all", *decisions.PRIORITIES):
        raise ValueError("Invalid review filter")
    if queue_id is not None and (not isinstance(queue_id, str) or len(queue_id) != 32):
        raise ValueError("Queue changed or expired")
    binding = json.dumps([model.snapshot_id, model.profile, kind, order, state, priority])
    records, obligations, by_id = base_queue(model, kind)
    with closing(database(model)) as db:
        summary_basis = "queue_created"
        if queue_id is None:
            revision = db.execute("SELECT COALESCE(MAX(rowid),0) FROM decisions").fetchone()[0]
            queue = list(zip(records, latest_many(db, obligations)))
            # Registered requirements do not establish complete source extraction.
            counts = decisions.aggregate((ob["id"] for _, ob in queue), (ob for _, ob in queue),
                                         source_fully_analyzed=False)
            counts["unprocessedCount"] = counts["counts"]["pending"] + counts["counts"]["unprocessed"]
            if order == "priority":
                queue.sort(key=lambda pair: decisions.PRIORITIES.index(pair[1]["priority"]))
            queue = [(r, ob) for r, ob in queue if (state == "all" or ob["state"] == state)
                     and (priority == "all" or ob["priority"] == priority)]
            queue_id = uuid.uuid4().hex
            now = time.time()
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM review_queues WHERE created < ?", (now - 7200,))
                db.execute("INSERT INTO review_queues VALUES (?,?,?,?)",
                           (queue_id, now, binding, json.dumps([ob["id"] for _, ob in queue])))
                db.execute("INSERT INTO review_queue_summaries VALUES (?,?)",
                           (queue_id, json.dumps(dict(revision=revision, counts=counts))))
                db.execute("DELETE FROM review_queues WHERE id IN (SELECT id FROM review_queues ORDER BY created DESC LIMIT -1 OFFSET 1000)")
                db.execute("DELETE FROM review_queue_summaries WHERE id NOT IN (SELECT id FROM review_queues)")
                db.commit()
            except BaseException:
                db.rollback()
                raise
            total = len(queue)
            page_queue = queue[offset:offset + 50]
        else:
            frozen = db.execute("SELECT created,binding,members FROM review_queues WHERE id=?", (queue_id,)).fetchone()
            if not frozen or frozen[0] < time.time() - 7200 or frozen[1] != binding:
                raise ValueError("Queue changed or expired")
            members = json.loads(frozen[2])
            if any(i not in by_id for i in members[offset:offset + 50]):
                raise ValueError("Queue changed or expired")
            summary = db.execute("SELECT body FROM review_queue_summaries WHERE id=?", (queue_id,)).fetchone()
            saved = json.loads(summary[0]) if summary else {}
            revision = db.execute("SELECT COALESCE(MAX(rowid),0) FROM decisions").fetchone()[0]
            if saved.get("revision") == revision and "counts" in saved:
                counts = saved["counts"]
                summary_basis = "current"
            else:
                current = latest_many(db, obligations)
                counts = decisions.aggregate((ob["id"] for ob in current), current, source_fully_analyzed=False)
                counts["unprocessedCount"] = counts["counts"]["pending"] + counts["counts"]["unprocessed"]
                summary_basis = "current"
                db.execute("INSERT OR REPLACE INTO review_queue_summaries VALUES (?,?)",
                           (queue_id, json.dumps(dict(revision=revision, counts=counts))))
            total = len(members)
            selected = [by_id[i] for i in members[offset:offset + 50]]
            page_queue = [(r, ob) for (r, _), ob in zip(selected, latest_many(db, [ob for _, ob in selected]))]
        items = []
        for record, ob in page_queue:
            items.append(dict(obligation=ob, title=record.get("title"), statement=record.get("statement"),
                              prioritySource="record" if record.get("priority") in decisions.PRIORITIES else "default",
                              anchors=[dict(id=a, span=model.anchor_spans[a],
                                            artifact=model.records[a].get("artifact"),
                                            hash=getattr(model.sources.get(model.records[a].get("artifact")), "hash", None))
                                       for a in ob["expectedBasis"] if a in model.anchor_spans]))
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, kinds=decisions.REVIEW_KINDS,
                total=total, queueId=queue_id, summary=counts, summaryBasis=summary_basis,
                filters=dict(order=order, state=state, priority=priority),
                items=items, next=offset+50 if offset+50 < total else None)


def history(model, target, kind, target_digest, before=None):
    ob = obligation(model, target, kind)
    if target_digest != ob["targetDigest"]:
        raise ValueError("Target changed")
    if before is not None and (type(before) is not int or before < 1):
        raise ValueError("Invalid history cursor")
    with closing(database(model)) as db:
        rows = db.execute(
            "SELECT body FROM decisions WHERE id=? AND version<? ORDER BY version DESC LIMIT 51",
            (ob["id"], before if before is not None else 9223372036854775807)).fetchall()
    items = [json.loads(row[0]) for row in rows[:50]]
    return dict(items=items, next=items[-1]["version"] if len(rows) > 50 else None)


def verify_current_basis(model, anchors):
    """Approval must refer to the registered source bytes that the reviewer saw."""
    import hashlib
    import source_index
    artifacts = {model.records.get(a, {}).get("artifact") for a in anchors}
    for artifact in artifacts:
        source = model.sources.get(artifact)
        if source is None or artifact in getattr(model, "stale", set()):
            raise ValueError("Source changed or unavailable; reload before approval")
        try:
            digest = hashlib.sha256()
            with source.path.open("rb") as stream:
                source.check(stream)
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
                source.check(stream)
            if digest.hexdigest() != source.hash:
                raise ValueError("Source changed; reload before approval")
        except (OSError, source_index.Changed) as exc:
            raise ValueError("Source changed or unavailable; reload before approval") from exc


def receipt(model, payload, actor):
    """Look up an exact submission after a lost response without writing a decision."""
    if (not isinstance(payload, dict) or not isinstance(payload.get('key'), str)
            or not 16 <= len(payload['key']) <= 128 or not isinstance(actor, str) or not actor):
        raise ValueError('Invalid receipt request')
    if (payload.get('snapshotId'), payload.get('profileId')) != (model.snapshot_id, model.profile):
        raise ValueError('Snapshot changed')
    path = check_relative_path(model.root, '.sael-workbench/spec-review.sqlite3')
    if not path.is_file():
        return dict(state='not-found')
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(model.root, '.sael-workbench/spec-review.sqlite3' + suffix)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
        row = db.execute('SELECT digest,body FROM decisions WHERE request_key=?', (payload['key'],)).fetchone()
    if not row:
        return dict(state='not-found')
    if row[0] != decisions.digest([payload, actor]):
        return dict(state='conflict')
    return dict(state='committed', decision=json.loads(row[1]))


def write(model, payload, actor):
    required = {"snapshotId", "profileId", "targetId", "targetDigest", "kind", "version", "action",
                "reason", "approvedScope", "key", "confirmed"}
    if (not isinstance(payload, dict) or set(payload) not in (required, required | {"correctionOf"})
            or payload["confirmed"] is not True):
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
    if "correctionOf" in payload and (type(payload["correctionOf"]) is not int
            or payload["correctionOf"] < 1 or payload["correctionOf"] != payload["version"]
            or not payload["reason"].strip()):
        raise ValueError("Correction requires current version and reason")
    ob = obligation(model, payload["targetId"], payload["kind"])
    if payload["action"] == "approve":
        basis = anchor_basis(model, ob["expectedBasis"])
        if not basis["approvable"] or any(basis.get(k) for k in (
                "unfetchedEvidence", "unconfirmedEvidence", "unknownEvidence", "unfetchedImplementationEvidence")):
            raise ValueError("Resolved source basis required")
    if payload["action"] == "approve":
        verify_current_basis(model, ob["expectedBasis"])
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
            updated.pop("correctionOf", None)
            from datetime import datetime, timezone
            updated["reviewer"] = actor
            updated["action"] = payload["action"]
            updated["recordedAt"] = datetime.now(timezone.utc).isoformat()
            updated["previousVersion"] = current["version"]
            if "correctionOf" in payload:
                updated["correctionOf"] = payload["correctionOf"]
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?)",
                       (ob["id"], updated["version"], payload["key"], fingerprint, json.dumps(updated, ensure_ascii=False)))
            db.execute("COMMIT")
            return updated
        except BaseException:
            db.execute("ROLLBACK")
            raise
