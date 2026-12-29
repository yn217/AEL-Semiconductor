"""Transactional, resumable SEC-025 coverage snapshots and indexed drilldown."""
import json
import hashlib
import sqlite3
import time

import ai_task_planner as planner
import coverage_metrics as metrics
from coverage_sources import AXES, FAMILIES, describe
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path

VERSION = "SEC025-1"
FIELDS = {"PROCESSED": "processed", "DEFINED": "defined", "APPROVED": "approved",
          "REACHABLE": "reachable", "PASS": "passed", "DECIDED": "decided", "EXECUTED": "executed"}


def open_db(root):
    rel = ".sael/coverage/metrics.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS snapshots(binding TEXT,id TEXT,family TEXT,axis TEXT,selection TEXT,
        source TEXT,state TEXT,status TEXT,cursor INTEGER,total TEXT,blockers TEXT,stats TEXT,created REAL,
        PRIMARY KEY(binding,id));
      CREATE TABLE IF NOT EXISTS members(binding TEXT,snapshot TEXT,id TEXT,ordinal INTEGER,
        processed INTEGER,defined INTEGER,approved INTEGER,reachable INTEGER,passed INTEGER,excluded INTEGER,
        refs TEXT,states TEXT,decided INTEGER,executed INTEGER,PRIMARY KEY(binding,snapshot,id));
      CREATE INDEX IF NOT EXISTS member_order ON members(binding,snapshot,ordinal);
      CREATE TABLE IF NOT EXISTS groups(binding TEXT,snapshot TEXT,groupId TEXT,member TEXT,
        PRIMARY KEY(binding,snapshot,groupId,member));
      CREATE INDEX IF NOT EXISTS group_member ON groups(binding,snapshot,member,groupId);
      CREATE TABLE IF NOT EXISTS issues(binding TEXT,snapshot TEXT,kind TEXT,id TEXT,count INTEGER,
        PRIMARY KEY(binding,snapshot,kind,id));
      CREATE TABLE IF NOT EXISTS counters(binding TEXT,snapshot TEXT,den INTEGER,num INTEGER,processed INTEGER,
        approved INTEGER,excluded INTEGER,approvedProcessed INTEGER,PRIMARY KEY(binding,snapshot));
      CREATE TABLE IF NOT EXISTS lineage(binding TEXT,snapshot TEXT,sourceVersion INTEGER,generation INTEGER,
        PRIMARY KEY(binding,snapshot));
      CREATE TABLE IF NOT EXISTS bindings(binding TEXT PRIMARY KEY,scope TEXT,profile TEXT,project TEXT,snapshot TEXT);
    """)
    return db


def _row(db, binding, sid):
    row = db.execute("SELECT family,axis,selection,source,state,status,cursor,total,blockers,stats FROM snapshots "
                     "WHERE binding=? AND id=?", (binding, sid)).fetchone()
    if not row:
        raise ValueError("coverage snapshot unavailable")
    f, axis, selection, source, state, status, cursor, total, blockers, stats = row
    return dict(family=f, axis=axis, selection=json.loads(selection), source=source, state=state, status=status,
                cursor=cursor, total=None if total is None else int(total), blockers=json.loads(blockers),
                stats=json.loads(stats) if stats else None)


def _stats(db, binding, sid, axis, state, blockers, recompute=False, expected_digest=None):
    if recompute:
        field = FIELDS[axis]
        den, num, processed, approved, excluded, approved_processed = db.execute(
            f"SELECT COUNT(*),COALESCE(SUM({field}),0),COALESCE(SUM(processed),0),COALESCE(SUM(approved),0),"
            "COALESCE(SUM(excluded),0),COALESCE(SUM(processed*approved),0) FROM members WHERE binding=? AND snapshot=?",
            (binding, sid)).fetchone()
    else:
        counts = db.execute("SELECT den,num,processed,approved,excluded,approvedProcessed FROM counters "
                            "WHERE binding=? AND snapshot=?", (binding, sid)).fetchone()
        den, num, processed, approved, excluded, approved_processed = counts or (0, 0, 0, 0, 0, 0)
    problems = dict(db.execute("SELECT kind,SUM(count) FROM issues WHERE binding=? AND snapshot=? GROUP BY kind",
                               (binding, sid)))
    known = state not in ("UNKNOWN", "SUPERSEDED")
    if expected_digest is None:
        h = hashlib.sha256()
        h.update(b"[")
        for i, (identity,) in enumerate(db.execute("SELECT id FROM members WHERE binding=? AND snapshot=? ORDER BY id", (binding, sid))):
            if i:
                h.update(b",")
            h.update(json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        h.update(b"]")
        expected_digest = "sha256-" + h.hexdigest()
    measured = "SYMBOLIC_REGION_MEASURE_UNDEFINED" not in blockers
    resolved = db.execute("SELECT COUNT(*) FROM members WHERE binding=? AND snapshot=? AND (approved OR excluded)",
                          (binding, sid)).fetchone()[0] if known else None
    return dict(expectedSetDigest=expected_digest, aggregationRevision=VERSION,
        denominator=den if known else None, numerator=num if known else None, knownMembers=den,
        processed=processed, approved=approved, approvedOfProcessed=approved_processed, excludedApproved=excluded,
        remaining=den-num if known else None, ratio=metrics.ratio_of(num, den, state) if known and measured else None,
        completionRemaining=den-resolved if known else None,
        display=metrics.display_percent(num, den) if known and measured else None,
        approvedRatio=metrics.ratio_of(approved, den, state) if measured else None,
        approvedOfProcessedRatio=metrics.ratio_of(approved_processed, processed, state) if measured else None,
        issues=problems, blockers=blockers, referenceOnly=state == "PROVISIONAL",
        complete=state == "FIXED" and not blockers and not problems and num == den and den > 0)


def refresh_entries(db, root, scope, binding, sid, snap):
    """Apply the source ledger's audited entry delta to a new immutable snapshot."""
    if snap["status"] != "PUBLISHED" or snap["family"] not in ("COV-003", "COV-005", "COV-006"):
        raise ValueError("incremental refresh requires a published source-entry metric")
    lineage = db.execute("SELECT sourceVersion,generation FROM lineage WHERE binding=? AND snapshot=?", (binding, sid)).fetchone()
    version = scope.get("storeVersion")
    if not lineage or type(lineage[0]) is not int or type(version) is not int or lineage[1] != scope.get("generation"):
        raise ValueError("source lineage unavailable")
    if version < lineage[0]:
        raise ValueError("source version moved backwards")
    desc, read = describe(root, scope, binding, snap["family"], snap["selection"])
    new_id = planner.digest([VERSION, binding, snap["family"], snap["axis"], snap["selection"], desc["token"]])
    if new_id == sid:
        return dict(snapshotId=sid, **snap)
    if snap["stats"]["issues"] or desc["total"] != snap["total"] or desc["state"] != snap["state"]:
        raise ValueError("expected set or denominator changed; rebuild required")
    from coverage_sources import open_store
    source = open_store(root, "source.sqlite3")
    try:
        events = source.execute("SELECT version,event,entry_id FROM audit_events WHERE scope_id=? AND generation=? "
            "AND version>? AND version<=? ORDER BY version", (scope["coverageScopeId"], scope["generation"], lineage[0], version)).fetchall()
        if len({v for v, _, _ in events}) != version-lineage[0] or any(
                event != "ENTRY_CHANGED" or not entry for _, event, entry in events):
            raise ValueError("non-entry source changes; rebuild required")
        changed = {entry for _, _, entry in events}
    finally:
        source.close()
    from source_coverage_ledger import current_view
    positions = {e["entryId"]: i for i, e in enumerate(current_view(scope)["rows"]) if e["entryId"] in changed}
    if set(positions) != changed:
        raise ValueError("entry membership changed")
    db.execute("BEGIN IMMEDIATE")
    try:
        existing = db.execute("SELECT status FROM snapshots WHERE binding=? AND id=?", (binding, new_id)).fetchone()
        if existing:
            if existing[0] != "PUBLISHED":
                raise ValueError("new snapshot already building")
            db.commit()
            return dict(snapshotId=new_id, **_row(db, binding, new_id))
        db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (binding, new_id, snap["family"], snap["axis"], json.dumps(snap["selection"]), desc["token"], snap["state"],
             "BUILDING", snap["total"], str(snap["total"]), json.dumps(desc["blockers"]), None, time.time()))
        db.execute("INSERT INTO members SELECT binding,?,id,ordinal,processed,defined,approved,reachable,passed,excluded,refs,states,decided,executed "
                   "FROM members WHERE binding=? AND snapshot=?", (new_id, binding, sid))
        db.execute("INSERT INTO groups SELECT binding,?,groupId,member FROM groups WHERE binding=? AND snapshot=?", (new_id, binding, sid))
        db.execute("INSERT INTO counters SELECT binding,?,den,num,processed,approved,excluded,approvedProcessed "
                   "FROM counters WHERE binding=? AND snapshot=?", (new_id, binding, sid))
        delta = [0] * 5
        for identity, pos in positions.items():
            m = read(pos, 1)[0]
            if m["id"] != identity:
                raise ValueError("source identity changed")
            old = db.execute("SELECT processed,defined,approved,reachable,passed,excluded,decided,executed FROM members "
                             "WHERE binding=? AND snapshot=? AND id=?", (binding, new_id, identity)).fetchone()
            if not old:
                raise ValueError("missing baseline member")
            old_groups = {g[0] for g in db.execute("SELECT groupId FROM groups WHERE binding=? AND snapshot=? AND member=?",
                                                   (binding, new_id, identity))}
            if old_groups != set(map(str, m["groups"])):
                raise ValueError("source grouping changed")
            fields = ("processed", "defined", "approved", "reachable", "passed", "excluded", "decided", "executed")
            values = [int(m[k]) for k in fields]
            idx = fields.index(FIELDS[snap["axis"]])
            before = [old[idx], old[0], old[2], old[5], old[0]*old[2]]
            after = [values[idx], values[0], values[2], values[5], values[0]*values[2]]
            delta = [d+a-b for d, a, b in zip(delta, after, before)]
            db.execute("UPDATE members SET processed=?,defined=?,approved=?,reachable=?,passed=?,excluded=?,decided=?,executed=?,refs=?,states=? "
                       "WHERE binding=? AND snapshot=? AND id=?", (*values, json.dumps(m["refs"]), json.dumps(m["states"]),
                                                                    binding, new_id, identity))
        db.execute("UPDATE counters SET num=num+?,processed=processed+?,approved=approved+?,excluded=excluded+?,"
                   "approvedProcessed=approvedProcessed+? WHERE binding=? AND snapshot=?", (*delta, binding, new_id))
        stats = _stats(db, binding, new_id, snap["axis"], snap["state"], desc["blockers"],
                       expected_digest=snap["stats"]["expectedSetDigest"])
        db.execute("UPDATE snapshots SET status='PUBLISHED',stats=? WHERE binding=? AND id=?", (json.dumps(stats), binding, new_id))
        db.execute("INSERT INTO lineage VALUES (?,?,?,?)", (binding, new_id, version, scope["generation"]))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return dict(snapshotId=new_id, **_row(db, binding, new_id))


def action(root, scope, operation, actor, reason, payload):
    binding = scope_binding(scope)
    db = open_db(root)
    try:
        db.execute("INSERT OR IGNORE INTO bindings VALUES (?,?,?,?,?)", (binding, scope["coverageScopeId"],
            scope["profileId"], scope.get("projectId"), scope["snapshotId"]))
        def historical(candidate):
            if not candidate or candidate == binding:
                return binding
            row = db.execute("SELECT 1 FROM bindings WHERE binding=? AND scope=? AND profile=? AND project IS ?",
                (candidate, scope["coverageScopeId"], scope["profileId"], scope.get("projectId"))).fetchone()
            if not row:
                raise ValueError("historical scope unavailable")
            return candidate
        if operation == "coverage-history":
            rows = db.execute("SELECT s.binding,s.id,s.family,s.axis,s.state,s.status,s.created FROM snapshots s "
                "JOIN bindings b ON b.binding=s.binding WHERE b.scope=? AND b.profile=? AND b.project IS ? "
                "ORDER BY s.created DESC LIMIT 100", (scope["coverageScopeId"], scope["profileId"], scope.get("projectId")))
            return dict(snapshots=[dict(binding=b, snapshotId=i, family=f, axis=a, state=d, status=s, created=t)
                                   for b, i, f, a, d, s, t in rows])
        if operation in ("coverage-page", "coverage-groups", "coverage-verify"):
            binding = historical(payload.get("historyBinding"))
        if operation == "coverage-catalog":
            return dict(families=[dict(id=k, name=v[0], source=v[1]) for k, v in FAMILIES.items()], axes=AXES)
        if operation == "coverage-start":
            family, axis = payload.get("family"), payload.get("axis")
            if family not in FAMILIES or axis not in AXES:
                raise ValueError("invalid coverage metric")
            selection = payload.get("selection") or {}
            desc, _ = describe(root, scope, binding, family, selection)
            sid = planner.digest([VERSION, binding, family, axis, selection, desc["token"]])
            total = desc["total"]
            state, blockers = desc["state"], desc["blockers"]
            if total is not None and total > 2**63-1:
                total, state = None, "UNKNOWN"
                blockers = [*blockers, "DENOMINATOR_EXCEEDS_INDEX_RANGE"]
            status = "BLOCKED" if total is None else "BUILDING"
            db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (binding, sid, family, axis, json.dumps(selection), desc["token"], state, status, 0,
                 str(total) if total is not None else None, json.dumps(blockers), None, time.time()))
            db.execute("INSERT OR IGNORE INTO lineage VALUES (?,?,?,?)",
                       (binding, sid, scope.get("storeVersion"), scope.get("generation")))
            return dict(snapshotId=sid, **_row(db, binding, sid))
        sid = payload.get("snapshotId")
        snap = _row(db, binding, sid)
        if operation == "coverage-refresh":
            return refresh_entries(db, root, scope, binding, sid, snap)
        if operation == "coverage-advance":
            size = payload.get("size", 500)
            if type(size) is not int or not 1 <= size <= 2000:
                raise ValueError("invalid chunk size")
            db.execute("BEGIN IMMEDIATE")
            try:
                snap = _row(db, binding, sid)
                if snap["status"] == "BUILDING":
                    desc, read = describe(root, scope, binding, snap["family"], snap["selection"])
                    if desc["token"] != snap["source"]:
                        raise ValueError("coverage source changed; start a new snapshot")
                    start = snap["cursor"]
                    end = min(snap["total"], start+size)
                    rows = read(start, end-start)
                    if len(rows) != end-start:
                        raise ValueError("expected-set adapter returned an incomplete chunk")
                    check, _ = describe(root, scope, binding, snap["family"], snap["selection"])
                    if check["token"] != snap["source"]:
                        raise ValueError("coverage source changed during read")
                    delta = [0] * 6
                    for i, m in enumerate(rows, start):
                        inserted = db.execute("INSERT OR IGNORE INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (binding, sid, m["id"], i, *(int(m[k]) for k in ("processed", "defined", "approved", "reachable", "passed", "excluded")),
                             json.dumps(m["refs"]), json.dumps(m["states"]), int(m["decided"]), int(m["executed"]))).rowcount
                        if not inserted:
                            db.execute("INSERT INTO issues VALUES (?,?,?,?,1) ON CONFLICT(binding,snapshot,kind,id) "
                                       "DO UPDATE SET count=count+1", (binding, sid, "DUPLICATE_EXPECTED", m["id"]))
                        else:
                            values = (1, int(m[FIELDS[snap["axis"]]]), int(m["processed"]), int(m["approved"]),
                                      int(m["excluded"]), int(m["processed"] and m["approved"]))
                            delta = [a+b for a, b in zip(delta, values)]
                            db.executemany("INSERT OR IGNORE INTO groups VALUES (?,?,?,?)",
                                ((binding, sid, str(g), m["id"]) for g in m["groups"]))
                    db.execute("INSERT INTO counters VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(binding,snapshot) DO UPDATE SET "
                        "den=den+excluded.den,num=num+excluded.num,processed=processed+excluded.processed,"
                        "approved=approved+excluded.approved,excluded=excluded+excluded.excluded,"
                        "approvedProcessed=approvedProcessed+excluded.approvedProcessed", (binding, sid, *delta))
                    status = "PUBLISHED" if end == snap["total"] else "BUILDING"
                    stats = _stats(db, binding, sid, snap["axis"], snap["state"], snap["blockers"]) if status == "PUBLISHED" else None
                    db.execute("UPDATE snapshots SET cursor=?,status=?,stats=? WHERE binding=? AND id=?",
                               (end, status, json.dumps(stats) if stats else None, binding, sid))
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return dict(snapshotId=sid, **_row(db, binding, sid))
        if operation == "coverage-cancel":
            db.execute("UPDATE snapshots SET status='CANCELLED' WHERE binding=? AND id=? AND status='BUILDING'", (binding, sid))
            return dict(snapshotId=sid, **_row(db, binding, sid))
        if operation == "coverage-resume":
            db.execute("UPDATE snapshots SET status='BUILDING' WHERE binding=? AND id=? AND status='CANCELLED'", (binding, sid))
            return dict(snapshotId=sid, **_row(db, binding, sid))
        if operation == "coverage-page":
            if snap["status"] != "PUBLISHED":
                return dict(snapshotId=sid, **snap, items=[])
            axis = payload.get("axis", snap["axis"])
            if axis not in FIELDS:
                raise ValueError("invalid axis")
            offset, limit = payload.get("offset", 0), payload.get("limit", 50)
            if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
                raise ValueError("invalid page")
            view = payload.get("view", "remaining")
            clause = {"remaining": f"m.{FIELDS[axis]}=0", "numerator": f"m.{FIELDS[axis]}=1",
                      "denominator": "1=1", "excluded": "m.excluded=1", "unapproved": "m.approved=0"}.get(view)
            if clause is None:
                raise ValueError("invalid drilldown")
            group = payload.get("group")
            params = [binding, sid]
            if group is not None:
                clause += " AND EXISTS(SELECT 1 FROM groups g WHERE g.binding=m.binding AND g.snapshot=m.snapshot AND g.member=m.id AND g.groupId=?)"
                params.append(str(group))
            where = "m.binding=? AND m.snapshot=? AND " + clause
            total = db.execute("SELECT COUNT(*) FROM members m WHERE " + where, params).fetchone()[0]
            rows = db.execute("SELECT m.id,m.processed,m.defined,m.approved,m.reachable,m.passed,m.excluded,m.refs,m.states,m.decided,m.executed "
                              "FROM members m WHERE " + where + " ORDER BY m.ordinal LIMIT ? OFFSET ?", [*params, limit, offset])
            items = [dict(id=r[0], processed=bool(r[1]), defined=bool(r[2]), approved=bool(r[3]), reachable=bool(r[4]),
                          passed=bool(r[5]), excluded=bool(r[6]), refs=json.loads(r[7]), states=json.loads(r[8]),
                          decided=bool(r[9]), executed=bool(r[10])) for r in rows]
            return dict(snapshotId=sid, whole=snap["stats"], filteredTotal=total, items=items, offset=offset)
        if operation == "coverage-groups":
            if snap["status"] != "PUBLISHED":
                raise ValueError("published snapshot required")
            field = FIELDS[snap["axis"]]
            offset = payload.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("invalid offset")
            rows = db.execute(f"SELECT g.groupId,COUNT(*),SUM(m.{field}) FROM groups g JOIN members m "
                "ON m.binding=g.binding AND m.snapshot=g.snapshot AND m.id=g.member "
                "WHERE g.binding=? AND g.snapshot=? GROUP BY g.groupId ORDER BY g.groupId LIMIT 50 OFFSET ?",
                (binding, sid, offset))
            return dict(groups=[dict(id=g, denominator=d, numerator=n) for g, d, n in rows], whole=snap["stats"])
        if operation == "coverage-verify":
            if snap["status"] != "PUBLISHED":
                raise ValueError("published snapshot required")
            fresh = _stats(db, binding, sid, snap["axis"], snap["state"], snap["blockers"], recompute=True)
            return dict(matches=fresh == snap["stats"], recomputed=fresh)
        if operation == "coverage-compare":
            other = payload.get("otherSnapshotId")
            other_binding = historical(payload.get("otherBinding"))
            second = _row(db, other_binding, other)
            if snap["status"] != "PUBLISHED" or second["status"] != "PUBLISHED" or any(
                    snap[k] != second[k] for k in ("family", "axis")):
                raise ValueError("compatible published snapshots required")
            added = db.execute("SELECT COUNT(*) FROM members n LEFT JOIN members o ON o.binding=? "
                "AND o.snapshot=? AND o.id=n.id WHERE n.binding=? AND n.snapshot=? AND o.id IS NULL",
                (binding, sid, other_binding, other)).fetchone()[0]
            removed = db.execute("SELECT COUNT(*) FROM members o LEFT JOIN members n ON n.binding=? "
                "AND n.snapshot=? AND n.id=o.id WHERE o.binding=? AND o.snapshot=? AND n.id IS NULL",
                (other_binding, other, binding, sid)).fetchone()[0]
            changed = db.execute("SELECT COUNT(*) FROM members o JOIN members n ON n.binding=? AND n.id=o.id "
                "WHERE o.binding=? AND o.snapshot=? AND n.snapshot=? AND o.states<>n.states",
                (other_binding, binding, sid, other)).fetchone()[0]
            return dict(added=added, removed=removed, changed=changed, before=snap["stats"], after=second["stats"],
                        selectionChanged=snap["selection"] != second["selection"], inheritedApprovals=[])
        raise ValueError("unknown coverage operation")
    finally:
        db.close()
