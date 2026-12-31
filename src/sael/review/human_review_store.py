"""Local, version-bound human decisions over published SEC-025 members."""
import json
import sqlite3
import time
from datetime import datetime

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
      CREATE TABLE IF NOT EXISTS audit_samples(id TEXT PRIMARY KEY, binding TEXT, metric TEXT,
        policy TEXT, body TEXT NOT NULL, at REAL);
      CREATE TABLE IF NOT EXISTS audit_checks(sample TEXT, target TEXT, decision_version INTEGER,
        actor TEXT, at REAL, PRIMARY KEY(sample,target,decision_version,actor));
    """)
    return db


def audit_sample_create(root, scope, sid, actor, size, seed):
    """Record a reproducible sample of a published metric without approving members."""
    pol, pd = policy(root)
    if not isinstance(actor, str) or actor not in pol["actors"] or not isinstance(pol["actors"][actor], list) or actor.upper().startswith("AI"):
        raise ValueError("registered local human reviewer required")
    if type(size) is not int or not 1 <= size <= 100 or not isinstance(seed, str) or not 1 <= len(seed) <= 128:
        raise ValueError("invalid audit sample size or seed")
    snap, fresh = dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED":
        raise ValueError("metric is stale or unpublished")
    rule = pol["families"].get(snap["family"], {})
    if not set(pol["actors"][actor]) & set(rule.get("roles", [])):
        raise ValueError("reviewer role does not cover this metric")
    binding = scope_binding(scope)
    src = dashboard.readonly(root, "metrics.sqlite3")
    try:
        count = src.execute("SELECT count(*) FROM members WHERE binding=? AND snapshot=?", (binding, sid)).fetchone()[0]
        if size > count:
            raise ValueError("sample exceeds population")
        def rank(member):
            return digest(["sha256-rank-v1", seed, binding, sid, member])
        src.create_function("audit_rank", 1, rank, deterministic=True)
        ids = [r[0] for r in src.execute("SELECT id FROM members WHERE binding=? AND snapshot=? "
                "ORDER BY audit_rank(id), id LIMIT ?", (binding, sid, size))]
    finally:
        src.close()
    body = dict(method="sha256-rank-v1", seed=seed, populationCount=count, metric=sid,
                binding=binding, policy=pd, actor=actor, sample=ids, approvedByAudit=[])
    sample_id = digest(body)
    db = store(root)
    try:
        db.execute("INSERT OR IGNORE INTO audit_samples VALUES (?,?,?,?,?,?)",
                   (sample_id, binding, sid, pd, json.dumps(body), time.time()))
    finally:
        db.close()
    return dict(body, id=sample_id)


def audit_sample_read(root, scope, sid, sample_id):
    if not isinstance(sample_id, str) or len(sample_id) != 64 or any(c not in "0123456789abcdef" for c in sample_id):
        raise ValueError("invalid audit sample id")
    _, pd = policy(root)
    db = store(root)
    try:
        row = db.execute("SELECT body FROM audit_samples WHERE id=? AND binding=? AND metric=? AND policy=?",
                         (sample_id, scope_binding(scope), sid, pd)).fetchone()
        if not row:
            raise ValueError("audit sample unavailable or policy changed")
        body = json.loads(row[0])
        ids = [digest([body["binding"], sid, member, pd]) for member in body["sample"]]
        marks = ",".join("?" for _ in ids)
        latest = {}
        for member, version, raw in db.execute("SELECT member,version,body FROM decisions WHERE binding=? AND metric=? "
                "AND member IN (" + marks + ") ORDER BY member,version", (body["binding"], sid, *ids)):
            latest[member] = (version, json.loads(raw)["state"])
        checks = set(db.execute("SELECT target,decision_version FROM audit_checks WHERE sample=?", (sample_id,)))
        _, fresh = dashboard.selected(root, scope, sid)
        return dict(body, id=sample_id, fresh=fresh, results=[dict(target=t, state=latest.get(i, (0, "PENDING"))[1],
                    version=latest.get(i, (0, "PENDING"))[0],
                    checked=(t, latest.get(i, (0, "PENDING"))[0]) in checks) for t, i in zip(body["sample"], ids)])
    finally:
        db.close()


def audit_sample_check(root, scope, sid, sample_id, target, version, actor):
    if not isinstance(sample_id, str) or len(sample_id) != 64:
        raise ValueError("invalid audit sample id")
    pol, pd = policy(root)
    snap, fresh = dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED":
        raise ValueError("metric is stale or unpublished")
    roles = pol["actors"].get(actor) if isinstance(actor, str) else None
    if (not isinstance(roles, list) or actor.upper().startswith("AI") or
            not set(roles) & set(pol["families"].get(snap["family"], {}).get("roles", []))):
        raise ValueError("registered local human reviewer required")
    if type(version) is not int or version < 1 or not isinstance(target, str):
        raise ValueError("review decision version required")
    binding = scope_binding(scope)
    db = store(root)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM audit_samples WHERE id=? AND binding=? AND metric=? AND policy=?",
                         (sample_id, binding, sid, pd)).fetchone()
        if not row or target not in json.loads(row[0])["sample"]:
            raise ValueError("target is not in this audit sample")
        member = digest([binding, sid, target, pd])
        current = db.execute("SELECT MAX(version) FROM decisions WHERE binding=? AND metric=? AND member=?",
                             (binding, sid, member)).fetchone()[0]
        if current != version:
            raise ValueError("review decision changed; reload sample")
        db.execute("INSERT OR IGNORE INTO audit_checks VALUES (?,?,?,?,?)", (sample_id, target, version, actor, time.time()))
        db.commit()
        return dict(target=target, version=version, checked=True)
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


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
        if record["decision"] != "APPROVE":
            decisions = [dict(x, revoked=True) if x["decision"] == "APPROVE" else x for x in decisions]
        decisions.append(record)
    return replace(base, decisions=tuple(decisions), state=last["state"],
                   version=rows[-1][0], seen_keys=tuple(r["key"] for r in records))


def dependencies(scope, sid, target, pol, pd, src, db, state_cache=None):
    """Resolve only declared dependencies against the same published metric."""
    binding = scope_binding(scope)
    queue = pol.get("reviewQueue", {}).get(binding, {}).get(sid, {})
    config = queue.get(target, {})
    if not isinstance(config, dict):
        raise ValueError("invalid review queue entry")
    def children(node):
        entry = queue.get(node, {})
        if not isinstance(entry, dict):
            raise ValueError("invalid review queue entry")
        deps = entry.get("dependencies", [])
        if (not isinstance(deps, list) or len(deps) > 100 or
            any(not isinstance(d, str) or not d or d == node for d in deps) or len(set(deps)) != len(deps)):
            raise ValueError("invalid review dependencies")
        return deps
    # Reopened transitive dependencies must block a new approval too.
    deps, seen, visiting = [], set(), {target}
    stack = [(target, iter(children(target)))]
    while stack:
        node, iterator = stack[-1]
        dep = next(iterator, None)
        if dep is None:
            visiting.remove(node)
            seen.add(node)
            stack.pop()
        elif dep in visiting:
            raise ValueError("cyclic review dependencies")
        elif dep not in seen:
            deps.append(dep)
            if len(deps) > 1000:
                raise ValueError("review dependency limit exceeded")
            visiting.add(dep)
            stack.append((dep, iter(children(dep))))
    result = []
    for dep in deps:
        if state_cache is not None and dep in state_cache:
            result.append(dict(target=dep, state=state_cache[dep]))
            continue
        exists = src.execute("SELECT 1 FROM members WHERE binding=? AND snapshot=? AND id=?",
                             (binding, sid, dep)).fetchone()
        oid = digest([binding, sid, dep, pd])
        latest = db.execute("SELECT body FROM decisions WHERE binding=? AND metric=? AND member=? ORDER BY version DESC LIMIT 1",
                            (binding, sid, oid)).fetchone() if exists else None
        state = json.loads(latest[0])["state"] if latest else ("PENDING" if exists else "UNRESOLVED")
        if state_cache is not None:
            state_cache[dep] = state
        result.append(dict(target=dep, state=state))
    return dict(severity=config.get("severity") if config.get("severity") in review.PRIORITIES else "UNEVALUATED",
                due=config.get("due"), dependencies=result,
                blocked=any(d["state"] != "APPROVED" for d in result))


DEFAULT_QUEUE_RANK = (-1, 0, float("inf"), float("inf"))


def queue_ranks(configs):
    """Compute ranks only for explicitly configured targets."""
    ranks = {}
    def timestamp(value):
        if value is None: return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None: raise ValueError()
            return dt.timestamp()
        except (ValueError, AttributeError, OverflowError):
            raise ValueError("queue dates require an ISO timestamp with timezone") from None
    for target, cfg in configs.items():
        if not isinstance(cfg, dict): raise ValueError("invalid review queue entry")
        severity = cfg.get("severity")
        ranks[target] = (review.PRIORITIES.index(severity) if severity in review.PRIORITIES else -1,
                         -len(cfg.get("dependencies", [])),
                         timestamp(cfg.get("due")) or float("inf"),
                         timestamp(cfg.get("created")) or float("inf"))
    return {target: rank for target, rank in ranks.items() if rank != DEFAULT_QUEUE_RANK}


def review_page_rows(src, binding, sid, ranks, offset, limit):
    """Page sparse ranked targets alongside the ordinal-indexed default group."""
    columns = "id,refs,processed,defined,approved,reachable,passed,decided,executed"
    if not ranks:
        return src.execute("SELECT " + columns + " FROM members WHERE binding=? AND snapshot=? "
                           "ORDER BY ordinal LIMIT ? OFFSET ?", (binding, sid, limit, offset)).fetchall()
    configured = []
    targets = list(ranks)
    for start in range(0, len(targets), 400):
        batch = targets[start:start + 400]
        marks = ",".join("?" for _ in batch)
        configured.extend((ranks[target], ordinal, target) for target, ordinal in src.execute(
            "SELECT id,ordinal FROM members WHERE binding=? AND snapshot=? AND id IN (" + marks + ")",
            (binding, sid, *batch)))
    configured.sort()
    before = [target for rank, _, target in configured if rank < DEFAULT_QUEUE_RANK]
    after = [target for rank, _, target in configured if rank > DEFAULT_QUEUE_RANK]
    # TEMP tables are connection-local, including on a read-only main database.
    src.execute("CREATE TEMP TABLE IF NOT EXISTS review_ranked_ids (id TEXT PRIMARY KEY) WITHOUT ROWID")
    src.execute("DELETE FROM review_ranked_ids")
    src.executemany("INSERT INTO review_ranked_ids VALUES (?)", ((target,) for _, _, target in configured))
    middle = (" FROM members INDEXED BY member_order WHERE binding=? AND snapshot=? "
              "AND NOT EXISTS (SELECT 1 FROM review_ranked_ids r WHERE r.id=members.id)")
    selected = before[offset:offset + limit]
    remaining = limit - len(selected)
    if remaining:
        middle_offset = max(0, offset - len(before))
        default_ids = [row[0] for row in src.execute(
            "SELECT id" + middle + " ORDER BY ordinal LIMIT ? OFFSET ?",
            (binding, sid, remaining, middle_offset))]
        selected.extend(default_ids)
        remaining -= len(default_ids)
        if remaining:
            count = src.execute("SELECT count(*)" + middle, (binding, sid)).fetchone()[0]
            after_offset = max(0, offset - len(before) - count)
            selected.extend(after[after_offset:after_offset + remaining])
    if not selected:
        return []
    marks = ",".join("?" for _ in selected)
    rows = src.execute("SELECT " + columns + " FROM members WHERE binding=? AND snapshot=? AND id IN ("
                       + marks + ")", (binding, sid, *selected))
    by_id = {row[0]: row for row in rows}
    return [by_id[target] for target in selected]


def bulk_classification(pol, binding, sid, family, target):
    """Validate the policy's evidence-backed classification before offering a group."""
    a = pol.get("bulkTargets", {}).get(binding, {}).get(sid, {}).get(target)
    rule = pol["families"].get(family, {})
    if not isinstance(a, dict) or a.get("equivalence") != "proven" or not a.get("evidenceRefs"):
        raise ValueError("bulk equivalence evidence unavailable: " + target)
    if a.get("severity") not in ("P2", "P3") or any(a.get(k) for k in review.BULK_BLOCKERS):
        raise ValueError("bulk target blocked: " + target)
    if any(k not in a for k in review.GROUP_KEY):
        raise ValueError("incomplete bulk classification: " + target)
    if (a["scope"] != binding or a["targetRevision"] != sid or a["reviewKind"] != rule.get("kind") or
            a["policyRevision"] != pol["revision"] or not isinstance(a["evidenceRefs"], list) or
            any(not isinstance(ref, str) or not ref.strip() for ref in a["evidenceRefs"])):
        raise ValueError("bulk classification revision mismatch: " + target)
    return a


def read_page(root, scope, sid, offset=0, limit=50, target=None):
    if offset < 0 or not 1 <= limit <= 100: raise ValueError("invalid review page")
    pol, pd = policy(root)
    snap, fresh = dashboard.selected(root, scope, sid)
    if snap["status"] != "PUBLISHED": raise ValueError("published metric required")
    src = dashboard.readonly(root, "metrics.sqlite3")
    db = store(root)
    try:
        db.execute("BEGIN")
        configs = pol.get("reviewQueue", {}).get(scope_binding(scope), {}).get(sid, {})
        binding = scope_binding(scope)
        if target is not None:
            if not isinstance(target, str) or not target or len(target) > 256:
                raise ValueError("invalid review target")
            rows = src.execute("SELECT id,refs,processed,defined,approved,reachable,passed,decided,executed "
                               "FROM members WHERE binding=? AND snapshot=? AND id=?", (binding, sid, target)).fetchall()
        else:
            rows = review_page_rows(src, binding, sid, queue_ranks(configs), offset, limit+1)
        ids = [digest([binding, sid, row[0], pd]) for row in rows[:limit]]
        histories = {}
        if ids:
            marks = ",".join("?" for _ in ids)
            for member, version, body in db.execute(
                    "SELECT member,version,body FROM decisions WHERE binding=? AND metric=? AND member IN ("
                    + marks + ") ORDER BY member,version", (binding, sid, *ids)):
                histories.setdefault(member, []).append((version, body))
        dependency_states = {}
        out = []
        for mid, refs, *values in rows[:limit]:
            flags = dict(zip(("processed", "defined", "approved", "reachable", "passed", "decided", "executed"), values))
            base = obligation(scope, sid, mid, json.loads(refs), flags, pol, pd, snap["family"])
            history = histories.get(base.id, [])
            o = replay(base, history)
            queue = dependencies(scope, sid, mid, pol, pd, src, db, dependency_states)
            try:
                a = bulk_classification(pol, scope_binding(scope), sid, snap["family"], mid)
                if not fresh or queue["blocked"] or not o.author or o.missing_evidence or o.state in ("APPROVED", "CANCELLED"):
                    raise ValueError("失効・依存未承認・根拠/作成者不足・判断済み")
                bulk = dict(eligible=True, group=digest([a[k] for k in review.GROUP_KEY]))
            except ValueError as exc:
                bulk = dict(eligible=False, reason=str(exc))
            followup = None
            if o.state == "DEFERRED" and o.decisions:
                last = o.decisions[-1]
                due = last.get("due")
                if isinstance(due, str) and last.get("owner"):
                    from datetime import date
                    followup = dict(due=due, owner=last["owner"], overdue=due < date.today().isoformat())
            out.append(dict(id=o.id, target=mid, version=o.version, state=o.state, bulk=bulk,
                            followup=followup,
                            missingEvidence=o.missing_evidence, roles=o.required_roles, refs=json.loads(refs),
                            queue=queue))
        return dict(items=out, fresh=fresh, policy=pol["revision"], nextOffset=offset+limit if len(rows)>limit else None)
    finally:
        src.close()
        db.close()


def decision_history(root, scope, sid, target, before=None, limit=25):
    """Page immutable decisions for the current policy-bound obligation."""
    if (not isinstance(target, str) or not target or len(target) > 256 or
            type(limit) is not int or not 1 <= limit <= 100 or
            (before is not None and (type(before) is not int or before < 1))):
        raise ValueError("invalid decision history page")
    _, pd = policy(root)
    snap, _ = dashboard.selected(root, scope, sid)
    if snap["status"] != "PUBLISHED":
        raise ValueError("published metric required")
    binding = scope_binding(scope)
    src = dashboard.readonly(root, "metrics.sqlite3")
    try:
        exists = src.execute("SELECT 1 FROM members WHERE binding=? AND snapshot=? AND id=?",
                             (binding, sid, target)).fetchone()
    finally:
        src.close()
    if not exists:
        raise ValueError("review target unavailable")
    member = digest([binding, sid, target, pd])
    db = store(root)
    try:
        rows = db.execute("SELECT version,body FROM decisions WHERE binding=? AND metric=? AND member=? "
                          "AND (? IS NULL OR version<?) ORDER BY version DESC LIMIT ?",
                          (binding, sid, member, before, before, limit + 1)).fetchall()
        items = []
        for version, body in rows[:limit]:
            record = json.loads(body)["record"]
            items.append(dict(version=version, **{k: record.get(k) for k in
                ("decision", "actor", "reason", "at", "targetRevision", "policyRevision", "evidenceDigest")}))
        return dict(items=items, nextBefore=items[-1]["version"] if len(rows) > limit else None)
    finally:
        db.close()


def decision_receipt(root, scope, sid, target, key, preview):
    """Read the exact committed decision after a response was lost."""
    if (not all(isinstance(v, str) and 0 < len(v) <= 256 for v in (sid, target, key, preview))
            or len(preview) != 64 or any(c not in "0123456789abcdef" for c in preview)):
        raise ValueError("invalid decision receipt")
    db = store(root)
    try:
        binding = scope_binding(scope)
        _, policy_digest = policy(root)
        member = digest([binding, sid, target, policy_digest])
        row = db.execute("""SELECT version,body FROM decisions
            WHERE binding=? AND metric=? AND member=? AND key=?""",
            (binding, sid, member, key)).fetchone()
        if row is None:
            return dict(found=False)
        body = json.loads(row[1])
        if body.get("preview") != preview:
            raise ValueError("decision receipt does not match preview")
        return dict(found=True, recovered=True, version=row[0], state=body["state"])
    finally:
        db.close()


def decide(root, scope, sid, target, actor, decision, reason, version, key, preview=None, commit=False, *, due=None, owner=None, _db=None):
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
    db = _db if _db is not None else store(root)
    try:
        if _db is None: db.execute("BEGIN IMMEDIATE")
        history = db.execute("SELECT version,body FROM decisions WHERE binding=? AND metric=? AND member=? ORDER BY version",
                             (scope_binding(scope), sid, base.id)).fetchall()
        current = replay(base, history)
        if decision == "APPROVE":
            src = dashboard.readonly(root, "metrics.sqlite3")
            try:
                queue = dependencies(scope, sid, target, pol, pd, src, db)
            finally:
                src.close()
            if queue["blocked"]:
                raise ValueError("review dependencies are not approved")
        extra = {}
        if decision == "DEFER":
            from datetime import date
            try:
                if not isinstance(due, str) or date.fromisoformat(due).isoformat() != due:
                    raise ValueError()
            except ValueError:
                raise ValueError("有効な保留期限が必要です。") from None
            if not isinstance(owner, str) or not owner.strip():
                raise ValueError("保留担当が必要です。")
            extra = dict(due=due, owner=owner.strip())
        token = digest([base.id, actor, decision, reason, version, key, pd] + ([extra] if extra else []))
        existing = db.execute("SELECT body FROM decisions WHERE key=?", (key,)).fetchone()
        if existing:
            if json.loads(existing[0]).get("preview") != token: raise ValueError("idempotency key reused")
            if _db is None: db.commit()
            return dict(applied=False, version=current.version, state=current.state)
        if commit and preview != token: raise ValueError("preview changed")
        if decision == "APPROVE" and not base.author:
            raise ValueError("target author must be identified before approval")
        updated, _ = review.apply_decision(current, dict(decision=decision, actor=actor, reason=reason, **extra),
            actor_roles=roles, idempotency_key=key, expected_version=version, now=time.time())
        if not commit:
            if _db is None: db.rollback()
            return dict(previewDigest=token, state=updated.state, version=updated.version)
        body = dict(key=key, preview=token, record=updated.decisions[-1], state=updated.state)
        db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?)",
                   (scope_binding(scope), sid, base.id, updated.version, key, json.dumps(body), time.time()))
        if _db is None: db.commit()
        return dict(applied=True, version=updated.version, state=updated.state)
    except BaseException:
        if _db is None: db.rollback()
        raise
    finally:
        if _db is None: db.close()


def review_summary(root, scope, sid):
    """Count obligations against the published expected set, never against a page."""
    pol, pd = policy(root)
    snap, fresh = dashboard.selected(root, scope, sid)
    if snap["status"] != "PUBLISHED":
        raise ValueError("published metric required")
    if not fresh or snap["state"] != "FIXED":
        return dict(denominatorState="UNKNOWN", fresh=fresh, expected=None, valid=None,
                    approved=None, excluded=None, remaining=None, processedRate=None, approvalRate=None)
    binding = scope_binding(scope)
    src = dashboard.readonly(root, "metrics.sqlite3")
    db = store(root)
    expected = valid = approved = 0
    states = {}
    try:
        # Read both sets consistently while decisions are being recorded.
        db.execute("BEGIN")
        members = src.execute("SELECT id FROM members WHERE binding=? AND snapshot=?", (binding, sid))
        dependency_states = {}
        while batch := members.fetchmany(400):
            targets = [(target, digest([binding, sid, target, pd])) for (target,) in batch]
            marks = ",".join("?" for _ in targets)
            # Fetch only the latest decision per member in one indexed batch.
            # Keep memory bounded independently of the published population.
            latest = dict(db.execute("""SELECT d.member,d.body FROM decisions d
                JOIN (SELECT member,MAX(version) AS version FROM decisions
                      WHERE binding=? AND metric=? AND member IN (""" + marks + """) GROUP BY member) m
                  ON d.member=m.member AND d.version=m.version
                WHERE d.binding=? AND d.metric=?""",
                (binding, sid, *(oid for _, oid in targets), binding, sid)))
            expected += len(targets)
            for target, oid in targets:
                raw = latest.get(oid)
                if raw is None:
                    states["PENDING"] = states.get("PENDING", 0) + 1
                    continue
                body = json.loads(raw)
                state = body["state"]
                if state == "APPROVED" and dependencies(scope, sid, target, pol, pd, src, db, dependency_states)["blocked"]:
                    state = "BLOCKED"
                states[state] = states.get(state, 0) + 1
                if body["record"]["decision"] != "REOPEN" and state != "BLOCKED":
                    valid += 1
                if state == "APPROVED":
                    approved += 1
        if policy(root)[1] != pd:
            raise ValueError("review policy changed")
        # This workflow does not grant exclusions. Proposals are not approved exclusions.
        return dict(denominatorState="FIXED", fresh=True, expected=expected, valid=valid,
                    approved=approved, excluded=0, remaining=expected-approved, states=states,
                    processedRate=valid/expected if expected else None,
                    approvalRate=approved/expected if expected else None)
    finally:
        db.rollback()
        db.close()
        src.close()


def bulk_decision_receipt(root, scope, sid, members, actor, reason, key, preview):
    """Resolve an interrupted bulk commit only when every member was recorded."""
    if (not isinstance(members, list) or not 2 <= len(members) <= 100
            or any(not isinstance(m, dict) or set(m) != {"target", "version"}
                   or not isinstance(m["target"], str) or type(m["version"]) is not int for m in members)
            or not isinstance(key, str) or not 0 < len(key) <= 256):
        raise ValueError("invalid bulk receipt")
    members = sorted(members, key=lambda m: m["target"])
    ids = [m["target"] for m in members]
    if len(set(ids)) != len(ids):
        raise ValueError("invalid bulk receipt")
    pol, pd = policy(root)
    binding = scope_binding(scope)
    snap, fresh = dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED":
        raise ValueError("metric is stale or unpublished")
    classifications = {t: bulk_classification(pol, binding, sid, snap["family"], t) for t in ids}
    attrs = [[classifications[t][k] for k in review.GROUP_KEY] for t in ids]
    token = digest([binding, sid, pd, members, actor, reason, key, attrs[0],
                    [classifications[t]["evidenceRefs"] for t in ids]])
    if preview != token or any(a != attrs[0] for a in attrs[1:]):
        raise ValueError("bulk receipt does not match preview")
    db = store(root)
    try:
        for entry in members:
            target = entry["target"]
            member = digest([binding, sid, target, pd])
            item_key = digest(["bulk", key, target])
            row = db.execute("SELECT body FROM decisions WHERE binding=? AND metric=? AND member=? AND key=?",
                             (binding, sid, member, item_key)).fetchone()
            if not row:
                return dict(found=False)
            expected = digest([member, actor, "APPROVE", reason, entry["version"], item_key, pd])
            if json.loads(row[0]).get("preview") != expected:
                raise ValueError("bulk receipt member does not match preview")
        return dict(found=True, recovered=True, applied=True, targets=ids,
                    evidence={t: classifications[t]["evidenceRefs"] for t in ids})
    finally:
        db.close()


def bulk_approve(root, scope, sid, members, actor, reason, key, preview=None, commit=False,
                 confirmed_targets=(), common_confirmed=False):
    """Approve only explicitly classified, equivalent members in one local transaction."""
    if not isinstance(members, list) or not 2 <= len(members) <= 100:
        raise ValueError("select between 2 and 100 targets")
    if any(not isinstance(m, dict) or set(m) != {"target", "version"} or
           not isinstance(m["target"], str) or type(m["version"]) is not int for m in members):
        raise ValueError("invalid bulk targets")
    members = sorted(members, key=lambda m: m["target"])
    ids = [m["target"] for m in members]
    if len(set(ids)) != len(ids) or not isinstance(key, str) or not key:
        raise ValueError("unique targets and request key required")
    pol, pd = policy(root)
    binding = scope_binding(scope)
    snap, fresh = dashboard.selected(root, scope, sid)
    if not fresh or snap["status"] != "PUBLISHED":
        raise ValueError("metric is stale or unpublished")
    classifications = {target: bulk_classification(pol, binding, sid, snap["family"], target) for target in ids}
    attrs = [[classifications[target][k] for k in review.GROUP_KEY] for target in ids]
    if any(a != attrs[0] for a in attrs[1:]):
        raise ValueError("bulk targets are not equivalent")
    token = digest([binding, sid, pd, members, actor, reason, key, attrs[0],
                    [classifications[t]["evidenceRefs"] for t in ids]])
    # Confirmation is a typed, exact acknowledgement of the preview members.
    # Truthy strings and duplicate or malformed target lists must never approve.
    if commit and (preview != token or common_confirmed is not True
                   or not isinstance(confirmed_targets, (list, tuple))
                   or len(confirmed_targets) != len(ids)
                   or any(not isinstance(t, str) for t in confirmed_targets)
                   or set(confirmed_targets) != set(ids)):
        raise ValueError("bulk preview and explicit confirmation required")
    db = store(root)
    try:
        db.execute("BEGIN IMMEDIATE")
        results = []
        for member in members:
            target = member["target"]
            item_key = digest(["bulk", key, target])
            args = (root, scope, sid, target, actor, "APPROVE", reason, member["version"], item_key)
            p = decide(*args, _db=db)
            if commit:
                results.append(decide(*args, preview=p.get("previewDigest"), commit=True, _db=db))
            else:
                results.append(p)
        if policy(root)[1] != pd:
            raise ValueError("bulk policy changed")
        if commit:
            db.commit()
        else:
            db.rollback()
        versions = {member["target"]: member["version"] for member in members}
        common_refs = set.intersection(*(set(classifications[t]["evidenceRefs"]) for t in ids))
        details = {target: dict(version=versions[target],
                   severity=classifications[target]["severity"],
                   evidenceRefs=classifications[target]["evidenceRefs"],
                   nonCommonEvidence=sorted(set(classifications[target]["evidenceRefs"]) - common_refs))
                   for target in ids}
        return dict(previewDigest=token, targets=ids, results=results, applied=commit,
                    evidence={t: classifications[t]["evidenceRefs"] for t in ids},
                    targetDetails=details, commonEvidence=sorted(common_refs),
                    classification=dict(zip(review.GROUP_KEY, attrs[0])))
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def gate_input(root, scope, sid, gate_id):
    """Produce approval evidence for an explicitly mapped completion gate.

    The gate snapshot is the scope binding. No final approval or waiver is inferred.
    """
    import completion_gate
    pol, pd = policy(root)
    binding = scope_binding(scope)
    mapping = pol.get("gateBindings", {}).get(binding, {}).get(gate_id)
    if (gate_id not in completion_gate.GATE_IDS or gate_id in ("GATE-029", "GATE-030")
        or not isinstance(mapping, dict) or mapping.get("metric") != sid):
        raise ValueError("explicit review gate binding required")
    snap, fresh = dashboard.selected(root, scope, sid)
    if snap["family"] != mapping.get("family"):
        raise ValueError("review gate family mismatch")
    if not fresh or snap["status"] != "PUBLISHED" or snap["state"] != "FIXED":
        return dict(snapshotDigest=binding, denominatorState="UNKNOWN", partial=True,
                    expectedSetRef=sid, unknownItems=True)
    src = dashboard.readonly(root, "metrics.sqlite3")
    db = store(root)
    expected, approved = [], []
    try:
        latest = {}
        for member, body in db.execute("""SELECT d.member,d.body FROM decisions d JOIN
            (SELECT member,MAX(version) version FROM decisions WHERE binding=? AND metric=? GROUP BY member) m
            ON d.member=m.member AND d.version=m.version WHERE d.binding=? AND d.metric=?""",
            (binding, sid, binding, sid)):
            latest[member] = json.loads(body)["state"]
        queue = pol.get("reviewQueue", {}).get(binding, {}).get(sid, {})
        for (target,) in src.execute("SELECT id FROM members WHERE binding=? AND snapshot=? ORDER BY id",
                                     (binding, sid)):
            expected.append(target)
            oid = digest([binding, sid, target, pd])
            if latest.get(oid) == "APPROVED":
                if target not in queue or not dependencies(scope, sid, target, pol, pd, src, db)["blocked"]:
                    approved.append(target)
        if policy(root)[1] != pd:
            raise ValueError("review policy changed")
        return dict(snapshotDigest=binding, denominatorState="FIXED", expectedSetRef=sid,
                    expectedSetDigest=completion_gate.set_digest(expected), expected=expected,
                    valid=approved, approved=approved, evidenceRefs=["human-review:" + sid + ":" + pd])
    finally:
        src.close()
        db.close()
