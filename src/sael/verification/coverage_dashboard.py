"""Read-only SEC-032 projections over SEC-025 snapshots and SEC-026 reports."""
import json
import sqlite3
from functools import lru_cache

import coverage_workbench as coverage
from coverage_sources import FAMILIES, describe
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path


@lru_cache(maxsize=128)
def published_state_counts(root, binding, sid, group, document):
    """Published snapshots are immutable. Reuse their scoped dimension counts."""
    db = readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("coverage index unavailable")
    try:
        status = db.execute("SELECT status FROM snapshots WHERE binding=? AND id=?", (binding, sid)).fetchone()
        if status != ("PUBLISHED",):
            raise ValueError("published snapshot required")
        base, args = "m.binding=? AND m.snapshot=?", [binding, sid]
        for value in (group, document):
            if value:
                base += " AND EXISTS(SELECT 1 FROM groups g WHERE g.binding=m.binding AND g.snapshot=m.snapshot AND g.member=m.id AND g.groupId=?)"
                args.append(value)
        den = db.execute(f"SELECT COUNT(*) FROM members m WHERE {base}", args).fetchone()[0]
        counts = {}
        for dimension, value, n in db.execute(f"""SELECT j.key,j.value,COUNT(*)
          FROM members m JOIN json_each(m.states) j WHERE {base}
            AND j.key IN ('processing','semantic','review','reachability','execution') AND j.type='text'
          GROUP BY j.key,j.value ORDER BY j.key,j.value""", args):
            counts.setdefault(dimension, {})[value] = n
        for dimension in ("processing", "semantic", "review", "reachability", "execution"):
            values = counts.setdefault(dimension, {})
            values["unrecorded"] = values.get("unrecorded", 0) + den - sum(values.values())
        return counts
    finally:
        db.close()


@lru_cache(maxsize=256)
def published_totals(root, binding, sid, group, document, field, clause, clause_args):
    """Cache exact counts by immutable snapshot and validated filter."""
    if field not in coverage.FIELDS.values():
        raise ValueError("invalid coverage field")
    db = readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("coverage index unavailable")
    try:
        if db.execute("SELECT status FROM snapshots WHERE binding=? AND id=?", (binding, sid)).fetchone() != ("PUBLISHED",):
            raise ValueError("published snapshot required")
        base, args = "m.binding=? AND m.snapshot=?", [binding, sid]
        for value in (group, document):
            if value:
                base += " AND EXISTS(SELECT 1 FROM groups g WHERE g.binding=m.binding AND g.snapshot=m.snapshot AND g.member=m.id AND g.groupId=?)"
                args.append(value)
        return db.execute(f"""SELECT COUNT(*),COALESCE(SUM(m.processed),0),COALESCE(SUM(m.approved),0),
          COALESCE(SUM(m.excluded),0),COALESCE(SUM(m.approved*m.excluded),0),
          COALESCE(SUM(m.{field}),0),COALESCE(SUM(CASE WHEN {clause} THEN 1 ELSE 0 END),0)
          FROM members m WHERE {base}""", [*clause_args, *args]).fetchone()
    finally:
        db.close()


def readonly(root, name):
    rel = ".sael/coverage/" + name
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm"):
        check_relative_path(root, rel + suffix)
    if not path.exists():
        return None
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def overview(root, scope):
    binding = scope_binding(scope)
    db = readonly(root, "metrics.sqlite3")
    latest = {}
    try:
        if db:
            for sid, family, axis, state, status, stats, created, selection in db.execute(
                """SELECT id,family,axis,state,status,stats,created,selection FROM
                (SELECT *,ROW_NUMBER() OVER(PARTITION BY family,axis,selection ORDER BY created DESC,id) AS rank
                 FROM snapshots WHERE binding=?) WHERE rank=1 ORDER BY created DESC,id""", (binding,)):
                latest.setdefault((family, axis, selection), dict(snapshotId=sid, family=family, axis=axis, state=state,
                    status=status, stats=json.loads(stats) if stats else None, created=created,
                    selection=json.loads(selection)))
        cards = []
        for family, (name, _) in FAMILIES.items():
            axes = [v for (f, _, _), v in latest.items() if f == family]
            cards.append(dict(family=family, name=name, snapshots=axes))
        return dict(binding=binding, scopeId=scope["coverageScopeId"], snapshot=scope["snapshotId"],
            profile=scope["profileId"], generation=scope["generation"], policy=scope.get("policyVersion"),
            denominatorState=scope.get("denominatorState"), cards=cards)
    finally:
        if db: db.close()


def selected(root, scope, sid):
    db = readonly(root, "metrics.sqlite3")
    if not db:
        raise ValueError("coverage index unavailable")
    binding = scope_binding(scope)
    try:
        snap = coverage._row(db, binding, sid)
        desc, _ = describe(root, scope, binding, snap["family"], snap["selection"])
        return snap, desc["token"] == snap["source"]
    finally:
        db.close()


def matrix(root, scope, sid, offset=0, limit=50):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid matrix page")
    snap, fresh = selected(root, scope, sid)
    if snap["status"] != "PUBLISHED":
        return dict(items=[], fresh=fresh, state=snap["state"], total=None)
    db = readonly(root, "metrics.sqlite3")
    try:
        docs = [d["sourceId"] for d in scope["documents"]]
        field = coverage.FIELDS[snap["axis"]]
        # A member contributes once to each document/secondary-group cell.
        sql = f"""SELECT a.groupId,b.groupId,COUNT(*),SUM(m.{field}),SUM(m.approved),SUM(m.excluded)
          FROM groups a JOIN groups b ON b.binding=a.binding AND b.snapshot=a.snapshot AND b.member=a.member
          JOIN members m ON m.binding=a.binding AND m.snapshot=a.snapshot AND m.id=a.member
          WHERE a.binding=? AND a.snapshot=? AND a.groupId IN (SELECT value FROM json_each(?))
            AND b.groupId NOT IN (SELECT value FROM json_each(?))
          GROUP BY a.groupId,b.groupId ORDER BY a.groupId,b.groupId LIMIT ? OFFSET ?"""
        encoded = json.dumps(docs)
        rows = db.execute(sql, (scope_binding(scope), sid, encoded, encoded, limit+1, offset)).fetchall()
        return dict(items=[dict(document=a, group=b, denominator=d, numerator=n, approved=v, excluded=x)
                            for a,b,d,n,v,x in rows[:limit]], nextOffset=offset+limit if len(rows)>limit else None,
                    fresh=fresh, state=snap["state"], axis=snap["axis"])
    finally:
        db.close()


def page(root, scope, sid, view="remaining", offset=0, limit=50, group=None, document=None,
         dimension=None, value=None):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid detail page")
    snap, fresh = selected(root, scope, sid)
    if snap["status"] != "PUBLISHED":
        return dict(items=[], fresh=fresh, state=snap["state"])
    db = readonly(root, "metrics.sqlite3")
    try:
        field = coverage.FIELDS[snap["axis"]]
        clause = {"remaining": "m.approved=0 AND m.excluded=0", "denominator": "1=1",
                  "numerator": f"m.{field}=1", "unmet": f"m.{field}=0",
                  "unprocessed": "m.processed=0", "excluded": "m.excluded=1",
                  "failed": "json_extract(m.states,'$.execution')='FAIL'",
                  "notRun": "json_extract(m.states,'$.execution')='NOT_RUN'",
                  "semanticUnknown": "json_extract(m.states,'$.semantic')='UNKNOWN'",
                  "unapproved": "m.approved=0"}.get(view)
        if view == "dimension":
            if dimension not in ("processing", "semantic", "review", "reachability", "execution") or not isinstance(value, str) or len(value) > 80:
                raise ValueError("invalid state dimension")
            clause = ("(COALESCE(json_type(m.states, ?) = 'text', 0) = 0 OR json_extract(m.states, ?) = 'unrecorded')" if value == "unrecorded"
                      else "json_extract(m.states, ?) = ? AND json_type(m.states, ?) = 'text'")
        if clause is None: raise ValueError("invalid view")
        view_clause = clause
        clause_args = []
        if view == "dimension":
            path = "$." + dimension
            clause_args = [path, path] if value == "unrecorded" else [path, value, path]
        args = [scope_binding(scope), sid, *clause_args]
        if group:
            clause += " AND EXISTS(SELECT 1 FROM groups g WHERE g.binding=m.binding AND g.snapshot=m.snapshot AND g.member=m.id AND g.groupId=?)"
            args.append(group)
        if document:
            clause += " AND EXISTS(SELECT 1 FROM groups g WHERE g.binding=m.binding AND g.snapshot=m.snapshot AND g.member=m.id AND g.groupId=?)"
            args.append(document)
        den, processed, approved, excluded, overlap, numerator, count = published_totals(
            str(root), scope_binding(scope), sid, group, document, field, view_clause, tuple(clause_args))
        # Dimensions overlap. Report each independently against the original
        # member set instead of adding their counts into a single denominator.
        state_counts = published_state_counts(str(root), scope_binding(scope), sid, group, document)
        whole_counts = published_state_counts(str(root), scope_binding(scope), sid, None, None)
        whole_den = sum(whole_counts["processing"].values())
        whole = published_totals(str(root), scope_binding(scope), sid, None, None, field,
                                 view_clause, tuple(clause_args))
        whole_n, whole_processed, whole_approved, whole_excluded, whole_overlap, whole_num, whole_filtered = whole
        rows = db.execute(f"""SELECT m.id,m.states,m.refs,m.processed,m.defined,m.approved,m.passed,m.excluded
          FROM members m WHERE m.binding=? AND m.snapshot=? AND {clause} ORDER BY m.ordinal LIMIT ? OFFSET ?""",
          [*args, limit+1, offset]).fetchall()
        known = snap["state"] not in ("UNKNOWN", "SUPERSEDED")
        return dict(items=[dict(id=i, states=json.loads(s), refs=json.loads(r)[:20], processed=bool(p), defined=bool(d),
                    approved=bool(a), passed=bool(v), excluded=bool(x)) for i,s,r,p,d,a,v,x in rows[:limit]],
                    nextOffset=offset+limit if len(rows)>limit else None, fresh=fresh, state=snap["state"], axis=snap["axis"],
                    denominator=den if known else None, knownMembers=den, numerator=numerator if known else None,
                    processed=processed, approved=approved, excluded=excluded,
                    stateCounts=state_counts, wholeDenominator=whole_den if known else None,
                    whole=dict(denominator=whole_n if known else None, numerator=whole_num if known else None,
                               processed=whole_processed, approved=whole_approved, excluded=whole_excluded,
                               remaining=whole_n-whole_approved-whole_excluded+whole_overlap if known else None,
                               filteredCount=whole_filtered),
                    remaining=den-approved-excluded+overlap if known else None, filteredCount=count)
    finally:
        db.close()


def gates(root, scope):
    db = readonly(root, "completion.sqlite3")
    if not db: return dict(available=False)
    try:
        binding = scope_binding(scope)
        row = db.execute("SELECT id,policy,body FROM evaluations WHERE binding=? ORDER BY created DESC LIMIT 1",
                         (binding,)).fetchone()
        if not row: return dict(available=False)
        from completion_workbench import load_policy, evaluate_current
        policy, _ = load_policy(db, binding, row[1])
        current = evaluate_current(root, scope, db, row[1], policy)
        from ai_task_planner import digest
        report = json.loads(row[2])
        return dict(available=True, evaluationId=row[0], fresh=digest([row[1], current]) == row[0],
                    overall=report["overall"], stage=report["targetStage"], gates=report["gates"])
    finally:
        db.close()


def quality_reports(root, scope):
    """Summaries of evaluations for exactly this document set, without source text.

    Source and raw-output freshness require evaluation revalidation. Holdout
    results are intentionally excluded from this shared dashboard.
    """
    hashes = [d.get("sha256") for d in scope.get("documents", [])]
    import re
    if not hashes or any(not isinstance(h, str) or not re.fullmatch(r"[a-f0-9]{64}", h) for h in hashes):
        return dict(available=False, reason="DOCUMENT_HASHES_REQUIRED", reports=[])
    db = readonly(root, "evaluation.sqlite3")
    if not db:
        return dict(available=False, reason="NO_EVALUATIONS", reports=[])
    from ai_task_planner import digest
    try:
        # Filter before returning rows so reports from other projects do not
        # appear in this scope. Distinct hashes accommodate repeated sources.
        rows = db.execute("""SELECT r.id,r.body,d.id,d.body FROM objects r JOIN objects d
          ON d.kind='dataset' AND d.id=json_extract(r.body,'$.datasetId')
          WHERE r.kind='report' AND d.reviewer IS NOT NULL AND json_extract(d.body,'$.partition') IN ('DEV','TUNE')
          AND NOT EXISTS(SELECT 1 FROM json_each(d.body,'$.documents') j WHERE
            json_extract(j.value,'$.sha256') NOT IN (SELECT value FROM json_each(?)))
          AND NOT EXISTS(SELECT 1 FROM json_each(?) h WHERE h.value NOT IN
            (SELECT json_extract(j.value,'$.sha256') FROM json_each(d.body,'$.documents') j))
          ORDER BY r.rowid DESC LIMIT 51""", (json.dumps(hashes), json.dumps(hashes))).fetchall()
        reports = []
        for ident, raw, dataset_id, dataset_raw in rows[:50]:
            body, dataset = json.loads(raw), json.loads(dataset_raw)
            if digest(body) != ident or digest(dataset) != dataset_id:
                continue
            metrics = body.get("score", {}).get("metrics", {})
            reports.append(dict(reportId=ident, datasetId=dataset_id, status=body.get("status"),
                configuration=body.get("configuration", {}).get("variant"), partition=dataset["partition"],
                metrics={k: metrics.get(k) for k in ("EVAL-001", "EVAL-002", "EVAL-003")},
                criticalMisses=len(body.get("criticalMisses", [])),
                criticalUnresolved=len(body.get("criticalUnresolved", []))))
        return dict(available=bool(reports), reports=reports, truncated=len(rows)>50,
                    freshness="NOT_REVALIDATED", scope="matching document hashes; DEV/TUNE only")
    finally:
        db.close()
