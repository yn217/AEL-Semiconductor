"""Read-only residual review and revision comparison over SEC-025 snapshots.

All identities are scoped to a binding, family and axis. This module never
changes a coverage member or launches a task.
"""

import csv
import io
import json

import coverage_dashboard
import coverage_workbench as ledger
from reference_workbench import scope_binding


def _snapshot(db, binding, sid):
    snap = ledger._row(db, binding, sid)
    if snap["status"] != "PUBLISHED":
        raise ValueError("Published coverage snapshot required")
    if snap["axis"] not in ledger.FIELDS:
        raise ValueError("Unknown coverage axis")
    return snap


def _filter(binding, sid, view, group=None, document=None, axis=None):
    if axis not in ledger.FIELDS:
        raise ValueError("Unknown coverage axis")
    field = ledger.FIELDS[axis]
    conditions = {"remaining": "m.approved=0 AND m.excluded=0", "unprocessed": "m.processed=0",
                  "unmet": f"m.{field}=0", "unapproved": "m.approved=0", "excluded": "m.excluded=1",
                  "all": "1=1"}
    if view not in conditions:
        raise ValueError("Invalid residual view")
    sql = "m.binding=? AND m.snapshot=? AND " + conditions[view]
    args = [binding, sid]
    for value in (group, document):
        if value:
            sql += (" AND EXISTS(SELECT 1 FROM groups g WHERE g.binding=m.binding AND g.snapshot=m.snapshot "
                    "AND g.member=m.id AND g.groupId=?)")
            args.append(value)
    return sql, args


def _member(row):
    mid, ordinal, processed, defined, approved, reachable, passed, excluded, refs, states, decided, executed = row
    refs = json.loads(refs)
    return dict(id=mid, ordinal=ordinal, processed=bool(processed), defined=bool(defined), approved=bool(approved),
                reachable=bool(reachable), passed=bool(passed), excluded=bool(excluded), refs=refs[:20], refCount=len(refs),
                states=json.loads(states), decided=bool(decided), executed=bool(executed))


_COLUMNS = "m.id,m.ordinal,m.processed,m.defined,m.approved,m.reachable,m.passed,m.excluded,m.refs,m.states,m.decided,m.executed"


def residual_page(root, scope, sid, *, view="remaining", offset=0, limit=50, group=None, document=None):
    """Return an immutable snapshot page and original-denominator breakdown.

    The filtered count is separate from the original denominator. Freshness is
    checked using the existing source token, not inferred from snapshot age.
    """
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid residual page")
    snap, fresh = coverage_dashboard.selected(root, scope, sid)
    binding = scope_binding(scope)
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    try:
        _snapshot(db, binding, sid)
        where, args = _filter(binding, sid, view, group, document, snap["axis"])
        base, base_args = _filter(binding, sid, "all", group, document, snap["axis"])
        denominator, processed, approved, excluded, approved_processed, overlap = db.execute(
            "SELECT COUNT(*),COALESCE(SUM(m.processed),0),COALESCE(SUM(m.approved),0),"
            "COALESCE(SUM(m.excluded),0),COALESCE(SUM(m.approved*m.processed),0),"
            "COALESCE(SUM(m.approved*m.excluded),0) FROM members m WHERE " + base, base_args).fetchone()
        count = db.execute("SELECT COUNT(*) FROM members m WHERE " + where, args).fetchone()[0]
        rows = db.execute("SELECT " + _COLUMNS + " FROM members m WHERE " + where +
                          " ORDER BY m.ordinal,m.id LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        known = snap["state"] not in {"UNKNOWN", "SUPERSEDED"}
        return dict(snapshotId=sid, family=snap["family"], axis=snap["axis"], denominatorState=snap["state"],
                    fresh=fresh, originalDenominator=denominator if known else None, knownMembers=denominator,
                    processed=processed, approved=approved, approvedOfProcessed=approved_processed,
                    excluded=excluded, approvalExclusionOverlap=overlap,
                    remaining=denominator-approved-excluded+overlap if known else None,
                    filteredCount=count, items=[_member(r) for r in rows],
                    nextOffset=offset+limit if offset+limit < count else None,
                    blockers=snap["blockers"], view=view,
                    workContext=dict(scopeId=scope["coverageScopeId"], modelDigest=snap["selection"].get("modelDigest"))
                    if fresh and snap["family"] == "COV-019" else None)
    finally:
        db.close()


def selection_page(root, scope, sid, *, view="remaining", group=None, offset=0):
    """Resolve a bounded batch of eligible IDs without starting work."""
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid selection offset")
    if group is not None and (not isinstance(group, str) or not 1 <= len(group) <= 1024):
        raise ValueError("Invalid selection group")
    snap, fresh = coverage_dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED" or snap["state"] in {"UNKNOWN", "SUPERSEDED"}:
        raise ValueError("Refresh the coverage snapshot before selection")
    where, args = _filter(scope_binding(scope), sid, view, group, axis=snap["axis"])
    where += " AND m.approved=0 AND m.excluded=0"
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    try:
        total = db.execute("SELECT COUNT(*) FROM members m WHERE " + where, args).fetchone()[0]
        ids = [r[0] for r in db.execute("SELECT m.id FROM members m WHERE " + where +
               " ORDER BY m.ordinal,m.id LIMIT 200 OFFSET ?", [*args, offset])]
        return dict(snapshotId=sid, ids=ids, total=total, offset=offset,
                    nextOffset=offset+len(ids) if offset+len(ids) < total else None,
                    execution="NOT_STARTED", approval="NOT_APPLIED")
    finally:
        db.close()


def preview(root, scope, sid, ids):
    """Preview selected residual members; never dispatch, approve or write.

    Selection is bounded and checked against the published snapshot. References
    are evidence pointers, not assumed executable task IDs.
    """
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 200 or
            any(not isinstance(i, str) or not i or len(i) > 1024 for i in ids)):
        raise ValueError("Select 1 to 200 member IDs")
    snap, fresh = coverage_dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED" or snap["state"] in {"UNKNOWN", "SUPERSEDED"}:
        raise ValueError("Refresh the coverage snapshot before preview")
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    try:
        selected = sorted(set(ids))
        rows = db.execute("SELECT " + _COLUMNS + " FROM members m WHERE m.binding=? AND m.snapshot=? AND m.id IN ("
                          + ",".join("?" for _ in selected) + ") ORDER BY m.ordinal,m.id",
                          [scope_binding(scope), sid, *selected]).fetchall()
        if len(rows) != len(selected):
            raise ValueError("Selection contains unknown members")
        members = [_member(r) for r in rows]
        # An approved exclusion is retained separately, never offered as a reprocess task.
        targets, skipped = [], []
        for m in members:
            if m["excluded"] or m["approved"]:
                skipped.append(dict(id=m["id"], reason="excluded" if m["excluded"] else "approved"))
            else:
                targets.append(dict(id=m["id"], refs=m["refs"], refCount=m["refCount"], states=m["states"]))
        return dict(snapshotId=sid, family=snap["family"], axis=snap["axis"], denominatorState=snap["state"],
                    targets=targets, skipped=skipped, duplicateSelections=len(ids)-len(selected),
                    execution="NOT_STARTED", approval="NOT_APPLIED")
    finally:
        db.close()


def generated_cell(root, scope, sid, member_id):
    """Read the exact generated cell referenced by a current coverage member."""
    import re
    import ai_task_planner as planner
    from coverage_sources import open_store
    from combination_workbench import wire_numbers

    if not isinstance(member_id, str) or not 1 <= len(member_id) <= 1024:
        raise ValueError("Invalid member ID")
    snap, fresh = coverage_dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED" or snap["family"] not in ("COV-014", "COV-015", "COV-016", "COV-017", "COV-018"):
        raise ValueError("Current generated coverage snapshot required")
    binding = scope_binding(scope)
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    try:
        row = db.execute("SELECT refs FROM members WHERE binding=? AND snapshot=? AND id=?",
                         (binding, sid, member_id)).fetchone()
    finally:
        db.close()
    refs = json.loads(row[0]) if row else []
    if snap["family"] == "COV-018":
        from sequence_workbench import GENERATOR
        selection = snap["selection"]
        run, dg, dimension = selection.get("runId"), selection.get("specDigest"), selection.get("dimension")
        if refs != [run] or run != planner.digest([binding, dg, GENERATOR]) or dimension not in ("state", "transition", "transitionPair"):
            raise ValueError("Transition identity changed")
        db = open_store(root, "sequences.sqlite3")
        try:
            row = db.execute("SELECT body FROM specs WHERE binding=? AND digest=?", (binding, dg)).fetchone()
            if not row:
                raise ValueError("Sequence specification unavailable")
            policy = json.loads(row[0])["policy"]
            transitions = policy.get("transitions", [])
            if dimension == "state":
                declared = member_id in policy.get("states", [])
            elif dimension == "transition":
                declared = any(t["id"] == member_id for t in transitions)
            else:
                try:
                    pair = json.loads(member_id)
                    by_id = {t["id"]: t for t in transitions}
                    declared = (isinstance(pair, list) and len(pair) == 2 and planner.canonical(pair) == member_id
                                and by_id[pair[0]]["to"] == by_id[pair[1]]["from"])
                except (ValueError, TypeError, KeyError):
                    declared = False
            if not declared:
                raise ValueError("Transition not declared")
            observed = bool(db.execute("SELECT 1 FROM coverage_items WHERE binding=? AND run=? AND kind=? AND id=?",
                                       (binding, run, dimension, member_id)).fetchone())
            return dict(memberId=member_id, runId=run, target=dimension, status="OBSERVED" if observed else "NOT_OBSERVED",
                        cell=dict(declared=member_id, observed=observed))
        finally:
            db.close()
    if len(refs) != 2 or not isinstance(refs[1], str) or not re.fullmatch(r"0|[1-9][0-9]{0,255}", refs[1]):
        raise ValueError("Generated cell reference unavailable")
    run, ordinal = refs
    if run != snap["selection"].get("runId"):
        raise ValueError("Run does not match snapshot")
    sequence = snap["family"] == "COV-017"
    db = open_store(root, "sequences.sqlite3" if sequence else "combinations.sqlite3")
    try:
        if sequence:
            if member_id != planner.digest([run, int(ordinal)]):
                raise ValueError("Sequence identity changed")
            result = db.execute("SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?",
                                (binding, run, ordinal)).fetchone()
            target = None
        else:
            run_row = db.execute("SELECT spec FROM runs WHERE binding=? AND id=?", (binding, run)).fetchone()
            spec_row = db.execute("SELECT body FROM specs WHERE binding=? AND digest=?", (binding, run_row[0])).fetchone() if run_row else None
            if not spec_row:
                raise ValueError("Combination specification unavailable")
            targets = json.loads(spec_row[0])["targets"]
            index = next((i for i, t in enumerate(targets) if planner.digest([run, int(ordinal), t]) == member_id), None)
            if index is None:
                raise ValueError("Combination identity changed")
            target = targets[index]
            result = db.execute("SELECT body FROM outputs WHERE binding=? AND run=? AND ordinal=? AND targetIndex=?",
                                (binding, run, ordinal, index)).fetchone()
        return wire_numbers(dict(memberId=member_id, runId=run, ordinal=ordinal, target=target,
                                 status="GENERATED" if result else "NOT_GENERATED",
                                 cell=json.loads(result[0]) if result else None))
    finally:
        db.close()


def history(root, scope, limit=100, family=None, axis=None):
    """List only snapshots belonging to the same project, profile and scope."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid history limit")
    if (family is not None and family not in ledger.FAMILIES) or (axis is not None and axis not in ledger.FIELDS):
        raise ValueError("Invalid history metric")
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        return []
    try:
        sql = ("SELECT s.binding,s.id,s.family,s.axis,s.state,s.created FROM snapshots s "
               "JOIN bindings b ON b.binding=s.binding WHERE b.scope=? AND b.profile=? AND b.project IS ? "
               "AND s.status='PUBLISHED'")
        args = [scope["coverageScopeId"], scope["profileId"], scope.get("projectId")]
        for field, value in (("family", family), ("axis", axis)):
            if value is not None:
                sql += " AND s." + field + "=?"
                args.append(value)
        rows = db.execute(sql + " ORDER BY s.created DESC,s.id LIMIT ?", [*args, limit]).fetchall()
        return [dict(binding=b, snapshotId=s, family=f, axis=a, denominatorState=d, created=t)
                for b, s, f, a, d, t in rows]
    finally:
        db.close()


def groups(root, scope, sid, *, group_ids=None, parent=None, offset=0, limit=50):
    """Project group memberships and calculate a distinct-ID union.

    A parent is an explicit membership filter, not an inferred hierarchy. Group
    counts may overlap; the union counts each member only once.
    """
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid group page")
    if group_ids is not None and (not isinstance(group_ids, list) or len(group_ids) > 200 or
            any(not isinstance(g, str) or not g or len(g) > 1024 for g in group_ids)):
        raise ValueError("Invalid group selection")
    snap, fresh = coverage_dashboard.selected(root, scope, sid)
    binding = scope_binding(scope)
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    try:
        _snapshot(db, binding, sid)
        field = ledger.FIELDS[snap["axis"]]
        base, args = _filter(binding, sid, "all", parent, axis=snap["axis"])
        grouped = ("SELECT g.groupId,COUNT(*),SUM(m." + field + "),SUM(m.approved),SUM(m.excluded) "
                   "FROM groups g JOIN members m ON m.binding=g.binding AND m.snapshot=g.snapshot AND m.id=g.member "
                   "WHERE " + base + " GROUP BY g.groupId ORDER BY g.groupId LIMIT ? OFFSET ?")
        rows = db.execute(grouped, [*args, limit + 1, offset]).fetchall()
        union_where, union_args = base, list(args)
        if group_ids is not None:
            if not group_ids:
                union_where += " AND 0"
            else:
                union_where += (" AND EXISTS(SELECT 1 FROM groups x WHERE x.binding=m.binding AND x.snapshot=m.snapshot "
                                "AND x.member=m.id AND x.groupId IN (SELECT value FROM json_each(?)))")
                union_args.append(json.dumps(sorted(set(group_ids))))
        n, met, approved, excluded = db.execute("SELECT COUNT(*),COALESCE(SUM(m." + field + "),0),"
            "COALESCE(SUM(m.approved),0),COALESCE(SUM(m.excluded),0) FROM members m WHERE " + union_where,
            union_args).fetchone()
        return dict(snapshotId=sid, family=snap["family"], axis=snap["axis"], denominatorState=snap["state"], fresh=fresh,
                    items=[dict(groupId=g, members=c, met=v, approved=a, excluded=x) for g, c, v, a, x in rows[:limit]],
                    nextOffset=offset+limit if len(rows)>limit else None,
                    union=dict(members=n, met=met, approved=approved, excluded=excluded),
                    selectedGroups=sorted(set(group_ids)) if group_ids is not None else None)
    finally:
        db.close()


def compare(root, scope, old_binding, old_sid, new_binding, new_sid, *, offset=0, limit=50, changes_only=True):
    """Compare stable member IDs across two immutable versions of the same metric.

    Changes to recorded state or references are not proof of semantic change.
    Both original denominators and the full state of each member remain visible.
    """
    if (type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100
            or type(changes_only) is not bool):
        raise ValueError("Invalid comparison page")
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    try:
        for binding in (old_binding, new_binding):
            allowed = db.execute("SELECT 1 FROM bindings WHERE binding=? AND scope=? AND profile=? AND project IS ?",
                                 (binding, scope["coverageScopeId"], scope["profileId"], scope.get("projectId"))).fetchone()
            if not allowed:
                raise ValueError("Historical scope unavailable")
        old, new = _snapshot(db, old_binding, old_sid), _snapshot(db, new_binding, new_sid)
        if (old["family"], old["axis"]) != (new["family"], new["axis"]):
            raise ValueError("Compare the same metric family and axis")
        flags = ("processed", "defined", "approved", "reachable", "passed", "excluded", "decided", "executed")
        changed = " OR ".join("a." + k + " IS NOT b." + k for k in (*flags, "states", "refs"))
        cte = """WITH a AS (SELECT * FROM members WHERE binding=? AND snapshot=?),
            b AS (SELECT * FROM members WHERE binding=? AND snapshot=?),
            ids AS (SELECT id FROM a UNION SELECT id FROM b),
            compared AS (SELECT ids.id, CASE WHEN a.id IS NULL THEN 'added' WHEN b.id IS NULL THEN 'removed'
            WHEN """ + changed + """ THEN 'record_changed' ELSE 'unchanged' END AS change
            FROM ids LEFT JOIN a ON a.id=ids.id LEFT JOIN b ON b.id=ids.id) """
        args = (old_binding, old_sid, new_binding, new_sid)
        counts = dict(db.execute(cte + "SELECT change,COUNT(*) FROM compared GROUP BY change", args))
        clause = " WHERE change!='unchanged'" if changes_only else ""
        # Join only the selected page to retrieve member details.
        query = cte + ", page AS (SELECT * FROM compared" + clause + " ORDER BY id LIMIT ? OFFSET ?) "
        rows = db.execute(query + "SELECT p.id,p.change,a.states,b.states,a.refs,b.refs FROM page p "
                          "LEFT JOIN a ON a.id=p.id LEFT JOIN b ON b.id=p.id ORDER BY p.id",
                          (*args, limit, offset)).fetchall()
        items = [dict(id=i, change=c, before=json.loads(a) if a is not None else None,
                      after=json.loads(b) if b is not None else None,
                      beforeRefs=json.loads(ar) if ar is not None else None,
                      afterRefs=json.loads(br) if br is not None else None) for i, c, a, b, ar, br in rows]
        total = sum(counts.values()) - (counts.get("unchanged", 0) if changes_only else 0)
        return dict(family=old["family"], axis=old["axis"],
                    before=dict(binding=old_binding, snapshotId=old_sid, denominatorState=old["state"],
                                expectedSetDigest=(old["stats"] or {}).get("expectedSetDigest")),
                    after=dict(binding=new_binding, snapshotId=new_sid, denominatorState=new["state"],
                               expectedSetDigest=(new["stats"] or {}).get("expectedSetDigest")),
                    counts=counts, total=total, items=items,
                    nextOffset=offset+limit if offset+limit < total else None)
    finally:
        db.close()


def _csv_value(value):
    """Prevent spreadsheet formula evaluation when opening untrusted IDs."""
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def csv_export(root, scope, sid, *, view="remaining", group=None, document=None):
    """Yield UTF-8-ready CSV chunks without loading the full result into memory.

    The first data row describes the original denominator and scope even when
    the filter is empty. The caller must close the generator on disconnect.
    """
    meta = residual_page(root, scope, sid, view=view, group=group, document=document, limit=1)
    binding = scope_binding(scope)
    db = coverage_dashboard.readonly(root, "metrics.sqlite3")
    if db is None:
        raise ValueError("Coverage index unavailable")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)

    def line(values):
        writer.writerow([_csv_value(v) for v in values])
        text = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        return text

    try:
        yield line(("recordType", "scopeId", "projectId", "profileId", "binding", "snapshotId", "family", "axis",
                    "denominatorState", "fresh", "originalDenominator", "processed", "approved", "excluded",
                    "approvalExclusionOverlap", "remaining", "view", "group", "document", "memberId", "states", "refs"))
        yield line(("scope", scope["coverageScopeId"], scope.get("projectId"), scope["profileId"], binding, sid,
                    meta["family"], meta["axis"], meta["denominatorState"], meta["fresh"], meta["originalDenominator"],
                    meta["processed"], meta["approved"], meta["excluded"], meta["approvalExclusionOverlap"],
                    meta["remaining"], view, group, document, "", "", ""))
        where, args = _filter(binding, sid, view, group, document, meta["axis"])
        cursor = db.execute("SELECT m.id,m.states,m.refs FROM members m WHERE " + where + " ORDER BY m.ordinal,m.id", args)
        while rows := cursor.fetchmany(500):
            for mid, states, refs in rows:
                yield line(("member", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "",
                            mid, states, refs))
    finally:
        db.close()
        buffer.close()
