"""Project current registered verification evidence into a scoped coverage view."""
from contextlib import closing, nullcontext
from hashlib import sha256
import json
import sqlite3

from security_confidentiality import check_relative_path
from sael.verification.plan_coverage import expectation_defined
from sael.verification.verification_impl_review import ROLE_APPLICABILITY, ROLE_ASPECTS
from sael.verification.verification_semantic_store import context


def missing_checkpoint_roles(checkpoints, required, confirmed):
    """Each checkpoint needs its own role evidence for this obligation."""
    return {cp: sorted(set(required) - confirmed.get(cp, set()))
            for cp in checkpoints if set(required) - confirmed.get(cp, set())}


def project(model, index, pattern_id, kind, offset=0, *, target=None, view="all"):
    if view not in ("all", "missing", "remaining", "pending", "stale"):
        raise ValueError("Invalid obligation filter")
    if kind not in ROLE_APPLICABILITY or type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid coverage scope")
    pattern = model.records.get(pattern_id, {})
    if pattern.get("kind") != "VerificationPattern" or model.profile not in pattern.get("profiles", ()):
        raise ValueError("Active verification pattern required")
    checkpoints = pattern.get("expected", ())
    trace_ids = index.get(pattern_id, ())
    if target is not None and hasattr(index, "lookup"):
        obligations, links = index.lookup(model, pattern_id)
        by_checkpoint = {cp: {target} for cp in obligations.get(target, ())}
        trace_ids = (tid for cp in by_checkpoint for role in ROLE_APPLICABILITY[kind]
                     for tid in links.get((cp, role), ()))
    elif target is None:
        by_checkpoint = {c["id"]: set(c.get("obligationRefs", ())) for c in checkpoints}
    else:
        # A write only needs the selected obligation's evidence, across all
        # checkpoints referring to it. Keep the public page denominator intact.
        by_checkpoint = {c["id"]: {target} for c in checkpoints if target in c.get("obligationRefs", ())}
    undefined = {cp["id"] for cp in checkpoints if cp["id"] in by_checkpoint
                 and not expectation_defined(cp.get("expected"))}
    expected = set().union(*by_checkpoint.values()) if by_checkpoint else set()
    checkpoints_by_obligation = {oid: [] for oid in expected}
    for cp, obligations in by_checkpoint.items():
        for oid in obligations:
            checkpoints_by_obligation[oid].append(cp)
    roles = {oid: {} for oid in expected}
    evidence = {oid: [] for oid in expected}
    findings = {oid: {} for oid in expected}

    def record_finding(cp, role, tid, state):
        for oid in by_checkpoint[cp]:
            item = findings[oid].setdefault(role, {"counts": {}, "examples": []})
            item["counts"][state] = item["counts"].get(state, 0) + 1
            if state != "CURRENT_MATCH" and len(item["examples"]) < 5:
                item["examples"].append({"traceId": tid, "checkpointId": cp, "state": state})

    path = check_relative_path(model.root, ".sael-workbench/verification-semantic.sqlite3")
    for suffix in ("-journal", "-wal", "-shm"):
        check_relative_path(model.root, ".sael-workbench/verification-semantic.sqlite3" + suffix)
    connection = closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) if path.exists() else nullcontext(None)
    required = set(ROLE_APPLICABILITY[kind])
    with connection as db:
        if db is not None:
            db.execute("BEGIN")
            scoped = db.execute("PRAGMA user_version").fetchone()[0] >= 1
            candidates = []
            for tid in trace_ids:
                trace = model.records[tid]
                role = trace.get("role", "").upper()
                cp = trace["from"].get("fieldId")
                if role in required and by_checkpoint.get(cp):
                    if cp in undefined:
                        record_finding(cp, role, tid, "EXPECTATION_UNDEFINED")
                    else:
                        candidates.append((tid, role, cp))
            for start in range(0, len(candidates), 250):
                batch = candidates[start:start+250]
                placeholders = ",".join("?" for _ in batch)
                latest = {}
                table = "scoped_judgment" if scoped else "judgment"
                profile_clause = " AND profile=?" if scoped else ""
                args = [item[0] for item in batch] + ([model.profile] if scoped else [])
                for tid, aspect, body in db.execute(
                    "SELECT j.trace,j.aspect,j.body FROM " + table + " j JOIN "
                    "(SELECT trace,aspect,MAX(version) version FROM " + table + " WHERE trace IN (" + placeholders +
                    ")" + profile_clause + " GROUP BY trace,aspect) latest USING(trace,aspect,version)"
                    + (" WHERE j.profile=?" if scoped else ""),
                    args + ([model.profile] if scoped else [])):
                    bucket = latest.setdefault(tid, {})
                    if aspect not in bucket:
                        bucket[aspect] = json.loads(body)
                for tid, role, cp in batch:
                    judgments = latest.get(tid, {})
                    aspects = ROLE_ASPECTS[role]
                    if not all(a in judgments and judgments[a].get("state") == "MATCH" for a in aspects):
                        state = ("MISMATCH" if any(judgments.get(a, {}).get("state") == "MISMATCH" for a in aspects)
                                 else "REVIEW_INCOMPLETE")
                        record_finding(cp, role, tid, state)
                        continue
                    ctx = context(model, tid)
                    if not ctx["eligible"] or ctx["reviewState"] != "approved":
                        record_finding(cp, role, tid, "LINK_UNAPPROVED")
                        continue
                    if not all(all(judgments[a].get(k) == ctx[k] for k in ("snapshotId", "profileId", "traceDigest"))
                               for a in aspects):
                        record_finding(cp, role, tid, "STALE")
                        continue
                    record_finding(cp, role, tid, "CURRENT_MATCH")
                    for oid in by_checkpoint[cp]:
                        roles[oid].setdefault(cp, set()).add(role)
                        evidence[oid].append([tid, ctx["traceDigest"], [(a, judgments[a].get("version")) for a in aspects]])
    missing = {oid: missing_checkpoint_roles(checkpoints_by_obligation[oid], required, roles[oid])
               for oid in expected}
    rows = [dict(obligationId=oid, missingRoles=sorted(set().union(*map(set, missing[oid].values()))),
                 missingRolesByCheckpoint=dict(sorted(missing[oid].items())[:10]),
                 missingCheckpointCount=len(missing[oid]), roleFindings=findings[oid],
                 checkpoints=sorted(checkpoints_by_obligation[oid])[:10],
                 checkpointCount=len(checkpoints_by_obligation[oid]),
                 basis=sha256(json.dumps([model.snapshot_id, model.profile, pattern_id, kind, oid,
                     sorted(checkpoints_by_obligation[oid]), sorted(evidence[oid])],
                     sort_keys=True).encode()).hexdigest()) for oid in sorted(expected)]
    from sael.verification.implementation_approval_store import decisions
    saved = decisions(model, pattern_id, kind, target)
    for row in rows:
        record = saved.get(row["obligationId"])
        row["decisionVersion"] = record["version"] if record else 0
        row["decision"] = (record["decision"] if record and record["basis"] == row["basis"]
                           else "STALE" if record else "PENDING")
        row["decisionEvidence"] = ({k: record.get(k) for k in ("actor", "at", "reason")}
                                   if record else None)
        if row["decision"] == "APPROVE" and row["missingRoles"]:
            row["decision"] = "STALE"
    approved = sum(row["decision"] == "APPROVE" for row in rows)
    excluded = sum(row["decision"] == "EXCLUDE" for row in rows)
    implemented = sum(not row["missingRoles"] for row in rows)
    remaining = [r for r in rows if r["decision"] not in ("APPROVE", "EXCLUDE")]
    pending = [r for r in remaining if not r["missingRoles"]]
    visible = rows
    if view == "missing":
        visible = [r for r in rows if r["missingRoles"]]
    elif view == "remaining":
        visible = remaining
    elif view == "pending":
        visible = pending
    elif view == "stale":
        visible = [r for r in rows if r["decision"] == "STALE"]
    return dict(patternId=pattern_id, kind=kind, denominator=len(rows), implemented=implemented,
                approved=approved, excluded=excluded,
                requiredAspects={role: ROLE_ASPECTS[role] for role in sorted(required)},
                remaining=len(rows)-approved-excluded, rule="required-role-aspects-current-match",
                view=view, filteredCount=len(visible), pendingCount=len(pending),
                start=offset, next=offset+50 if target is None and offset+50 < len(visible) else None,
                items=visible[offset:offset+50])
