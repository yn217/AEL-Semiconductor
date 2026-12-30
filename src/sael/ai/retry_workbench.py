"""Bounded SEC-027 requeue planning and fenced local execution."""
import json
import sqlite3
import time

from ai_task_planner import canonical, digest
from completion_workbench import db_open as completion_db, load_evaluation
from coverage_sources import describe
from coverage_workbench import FIELDS, _row, open_db as coverage_db
from reference_workbench import scope_binding
from run_ledger import RunLedger
from security_confidentiality import check_relative_path

STRATEGIES = ("RESUME", "RETRY_TRANSIENT", "SPLIT_SOURCE", "SPLIT_PERSPECTIVE", "EXPAND_CONTEXT",
              "CHANGE_PROMPT", "CHANGE_MODEL", "BLIND_REVIEW", "DIFFERENTIAL_REVIEW",
              "DETERMINISTIC_CHECK", "SOLVER_CHECK", "HUMAN_REVIEW", "REPAIR_MODEL", "REVALIDATE", "WAIT_RESOURCE")
REASONS = {
    "RTY-001": ("SPLIT_SOURCE",), "RTY-002": ("SPLIT_SOURCE",), "RTY-003": ("SPLIT_SOURCE",),
    "RTY-004": ("SPLIT_PERSPECTIVE",), "RTY-005": ("CHANGE_PROMPT",),
    "RTY-006": ("CHANGE_PROMPT",), "RTY-007": ("DETERMINISTIC_CHECK",),
    "RTY-008": ("EXPAND_CONTEXT",), "RTY-009": ("EXPAND_CONTEXT",),
    "RTY-010": ("BLIND_REVIEW", "DIFFERENTIAL_REVIEW"), "RTY-011": ("BLIND_REVIEW",),
    "RTY-012": ("HUMAN_REVIEW",), "RTY-013": ("DETERMINISTIC_CHECK",),
    "RTY-014": ("DETERMINISTIC_CHECK",), "RTY-015": ("SOLVER_CHECK",),
    "RTY-016": ("REPAIR_MODEL",), "RTY-017": ("REVALIDATE",),
    "RTY-018": ("RESUME", "RETRY_TRANSIENT"), "RTY-019": ("WAIT_RESOURCE",), "RTY-020": ("REVALIDATE",),
}
LOCAL = {"DETERMINISTIC_CHECK", "SOLVER_CHECK", "HUMAN_REVIEW", "REPAIR_MODEL", "WAIT_RESOURCE",
         "DIFFERENTIAL_REVIEW"}
STATES = ("READY", "WAIT_DEPENDENCY", "WAIT_RESOURCE", "LEASED", "RUNNING", "PARTIAL",
          "VALIDATED", "RETRY_WAIT", "ESCALATED", "BLOCKED", "CANCELLED", "SUPERSEDED", "STALE", "PAUSED")
INSTRUCTIONS = {
    "RESUME": "未処理の義務のみを継続する。",
    "RETRY_TRANSIENT": "同じ入力と契約で一時障害から再試行する。",
    "SPLIT_SOURCE": "指定された原文範囲を条件・例外・脚注と合わせて確認する。",
    "SPLIT_PERSPECTIVE": "指定観点の問いに限定して原文を分析する。",
    "EXPAND_CONTEXT": "追加原文の定義と優先順位を確認して判断する。",
    "CHANGE_PROMPT": "条件式と例外を個別に抽出し、それぞれ原文位置を示す。",
    "CHANGE_MODEL": "承認済みモデルプロファイルの契約に従う。",
    "BLIND_REVIEW": "先行回答を参照せず原文から独立に判断する。",
    "DIFFERENTIAL_REVIEW": "不一致の根拠を原文に照らして比較する。",
}


def open_db(root):
    rel = ".sael/coverage/retry.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS policies(binding TEXT,id TEXT,body TEXT,author TEXT,reviewer TEXT,PRIMARY KEY(binding,id));
      CREATE TABLE IF NOT EXISTS jobs(binding TEXT,id TEXT,body TEXT,state TEXT,created REAL,PRIMARY KEY(binding,id));
      CREATE TABLE IF NOT EXISTS members(binding TEXT,obligation TEXT,job TEXT,active INTEGER,PRIMARY KEY(binding,obligation,job));
      CREATE UNIQUE INDEX IF NOT EXISTS active_member ON members(binding,obligation) WHERE active=1;
      CREATE TABLE IF NOT EXISTS events(binding TEXT,job TEXT,kind TEXT,body TEXT,created REAL);
      CREATE INDEX IF NOT EXISTS job_order ON jobs(binding,state,created);
    """)
    return db


def ledger_open(root):
    rel = ".sael/coverage/retry-runs.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    return RunLedger(path)


def event(db, binding, job, kind, body):
    db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (binding, job, kind, canonical(body), time.time()))


def get_job(db, binding, jid):
    row = db.execute("SELECT body,state,created FROM jobs WHERE binding=? AND id=?", (binding, jid)).fetchone()
    if not row:
        raise ValueError("retry job unavailable")
    body = json.loads(row[0])
    if digest(body) != jid:
        raise ValueError("retry job changed")
    return body, row[1], row[2]


def get_policy(db, binding, pid):
    row = db.execute("SELECT body,author,reviewer FROM policies WHERE binding=? AND id=?", (binding, pid)).fetchone()
    if not row or digest(json.loads(row[0])) != pid or not row[2]:
        raise ValueError("approved retry policy required")
    return json.loads(row[0])


def policy_body(p):
    if not isinstance(p, dict) or not p.get("revision"):
        raise ValueError("policy revision required")
    limits = dict(maxAttempts=6, maxTransient=3, maxStrategy=2, batch=20, workers=1,
                  leaseSeconds=300, backoffSeconds=30, agingSeconds=300)
    for k, default in limits.items():
        v = p.get(k, default)
        if type(v) is not int or not 1 <= v <= {"batch": 100, "workers": 16, "leaseSeconds": 3600,
                "backoffSeconds": 86400, "agingSeconds": 86400}.get(k, 20):
            raise ValueError("invalid retry limit: " + k)
        limits[k] = v
    models = p.get("allowedModels") or []
    if not isinstance(models, list) or any(not isinstance(m, str) or not m for m in models):
        raise ValueError("invalid allowed models")
    return dict(revision=p["revision"], **limits, strategies=list(STRATEGIES), allowedModels=sorted(set(models)))


def human(actor):
    return isinstance(actor, str) and bool(actor.strip()) and actor.lower() != "ai" and not actor.lower().startswith("ai:")


def current_evaluation(root, scope, eid):
    from completion_workbench import evaluate_current, load_policy
    binding = scope_binding(scope)
    db = completion_db(root)
    try:
        pid, report = load_evaluation(db, binding, eid)
        policy, _ = load_policy(db, binding, pid)
        if digest([pid, evaluate_current(root, scope, db, pid, policy)]) != eid:
            raise ValueError("gate evaluation stale")
        return report
    finally:
        db.close()


def change_binding_preview(root, scope, shard, parent, actor, reason, payload):
    """Bind one page of an applied change manifest to current Pass obligations.

    A match is a planning candidate only. It never imports an old PASS or
    bypasses the retry policy, evaluation and independent review gates.
    """
    import change_workbench
    from run_workbench import key

    page = change_workbench.action(root, scope, "change-requeue", actor, reason, {
        "planId": payload.get("planId"), "offset": payload.get("offset", 0),
        "limit": payload.get("limit", 50),
    })
    expected = payload.get("manifestDigest")
    if (payload.get("offset", 0) and not expected) or (expected and expected != page["manifestDigest"]):
        raise ValueError("change manifest changed; restart preview")
    by_occurrence = {}
    for entry in parent.get("primary", []):
        by_occurrence.setdefault(entry["occurrenceId"], {})[key(entry)] = entry
    items = []
    for item in page["items"]:
        result = dict(item, obligations=[])
        if item["kind"] != "PRIMARY":
            result["bindingStatus"] = "DEPENDENCY_REVIEW_REQUIRED"
        else:
            oid = item.get("occurrenceId")
            source = shard["occurrenceRefs"].get(oid)
            matches = by_occurrence.get(oid, {})
            if not oid or not source or not source.get("digest") or not matches:
                result["bindingStatus"] = "UNMAPPED"
            else:
                result["bindingStatus"] = "REUSE_REVIEW_REQUIRED" if item["action"] == "VERIFY_REUSE" else "REANALYSIS_CANDIDATE"
                result["obligations"] = [dict(key=k, sourceDigest=source["digest"],
                    perspectiveId=e["perspectiveId"]) for k, e in sorted(matches.items())]
        items.append(result)
    return dict(planId=page["planId"], manifestDigest=page["manifestDigest"],
                taskId=parent["taskId"], inputDigest=parent["inputDigest"], items=items,
                nextOffset=page["nextOffset"], executionReady=False,
                requiredBinding="Retry policy and current gate evaluation required")


def plan_batch(root, scope, shard, parent, db, payload):
    binding = scope_binding(scope)
    policy = get_policy(db, binding, payload.get("policyId"))
    report = current_evaluation(root, scope, payload.get("evaluationId"))
    gid = payload.get("gateId")
    if gid not in report["gates"]:
        raise ValueError("gate unavailable")
    g = report["gates"][gid]
    if g["status"] in ("PASS", "WAIVED", "NOT_APPLICABLE"):
        raise ValueError("gate has no retry obligation")
    if g["status"] == "BLOCKED":
        return dict(blockedBy=g["dependencyEvaluationRefs"], jobs=[], reason="UPSTREAM_FIRST")
    sid = payload.get("snapshotId")
    if sid not in g.get("evidenceRefs", []):
        raise ValueError("snapshot not bound to gate")
    axis = payload.get("axis", "PROCESSED")
    if axis not in ("PROCESSED", "APPROVED"):
        raise ValueError("processing or approval axis required")
    inferred = set()
    for why in g.get("reasons", []):
        if "STALE" in why: inferred.add("RTY-020")
        elif "OUTPUT" in why: inferred.add("RTY-002")
        elif "MISSING_OBLIGATIONS" in why: inferred.add("RTY-001")
    if payload.get("axis") == "APPROVED":
        inferred.add("RTY-011")
    reasons = sorted(set(payload.get("reasonCodes") or inferred or ["RTY-012"]))
    if any(r not in REASONS for r in reasons):
        raise ValueError("unknown retry reason")
    strategy = payload.get("strategy") or REASONS[reasons[0]][0]
    if strategy not in {s for r in reasons for s in REASONS[r]}:
        raise ValueError("strategy does not match cause")
    model = payload.get("modelProfileRef")
    if strategy == "CHANGE_MODEL" and model not in policy["allowedModels"]:
        raise ValueError("approved model profile required")
    if model and model not in policy["allowedModels"]:
        raise ValueError("model profile outside policy")
    if strategy == "EXPAND_CONTEXT" and not payload.get("extraContext"):
        raise ValueError("additional source context required")
    from run_workbench import key
    primary = {}
    for entry in parent["primary"]:
        primary.setdefault(entry["occurrenceId"], []).append(entry)
    cdb = coverage_db(root)
    try:
        snap = _row(cdb, binding, sid)
        desc, _ = describe(root, scope, binding, snap["family"], snap["selection"])
        source = cdb.execute("SELECT source FROM snapshots WHERE binding=? AND id=?", (binding, sid)).fetchone()[0]
        if snap["status"] != "PUBLISHED" or source != desc["token"]:
            raise ValueError("coverage snapshot stale")
        offset = payload.get("offset", 0)
        if type(offset) is not int or offset < 0:
            raise ValueError("invalid cursor")
        field = FIELDS[axis]
        rows = cdb.execute(f"SELECT id,refs FROM members WHERE binding=? AND snapshot=? AND {field}=0 "
                           "AND excluded=0 ORDER BY ordinal LIMIT ? OFFSET ?", (binding, sid, policy["batch"], offset)).fetchall()
    finally:
        cdb.close()
    entries, unmapped = [], []
    for mid, refs in rows:
        matches = {key(e): e for ref in [mid, *json.loads(refs)] for e in primary.get(ref, [])}
        if len(matches) != 1:
            unmapped.append(mid)
            continue
        k, e = next(iter(matches.items()))
        occurrence = e["occurrenceId"]
        source = shard["occurrenceRefs"].get(occurrence)
        if not source or not source.get("digest"):
            unmapped.append(mid)
            continue
        entries.append(dict(memberId=mid, key=k, entry=e, sourceDigest=source["digest"]))
    if len({e["key"] for e in entries}) != len(entries):
        raise ValueError("duplicate primary mapping")
    context = list(parent.get("supplementary", []))
    known = {e["occurrenceId"] for e in context} | {e["entry"]["occurrenceId"] for e in entries}
    for oid in sorted(set(payload.get("extraContext") or [])):
        ref = shard["occurrenceRefs"].get(oid)
        if not ref or not ref.get("digest"):
            raise ValueError("context source unavailable")
        if oid not in known:
            context.append(dict(occurrenceId=oid, digest=ref["digest"], status="AVAILABLE", required=True))
            known.add(oid)
    if any(c.get("required") and c.get("status") != "AVAILABLE" for c in context):
        raise ValueError("required context unavailable")
    budget = dict(parent.get("budgetManifest") or {})
    model_limits = shard["plan"].get("model") or {}
    if budget and model_limits:
        primary_tokens = sum(shard["occurrenceRefs"][oid].get("tokens", 0)
                             for oid in {e["entry"]["occurrenceId"] for e in entries})
        context_tokens = sum(shard["occurrenceRefs"].get(c["occurrenceId"], {}).get("tokens", 0) for c in context)
        total = primary_tokens + context_tokens + budget.get("instructionTokensEstimate", 0) + \
            budget.get("outputTokensReserve", 0) + budget.get("safetyTokensReserve", 0)
        if total > model_limits.get("contextLimit", 0):
            raise ValueError("context budget exceeded; reduce batch")
        budget.update(primaryTokensEstimate=primary_tokens, supplementaryTokensEstimate=context_tokens)
    body = dict(policyId=payload["policyId"], evaluationId=payload["evaluationId"], gateId=gid,
                snapshotId=sid, axis=axis, parentTask=parent["taskId"], parentInput=parent["inputDigest"],
                reasonCodes=reasons, strategy=strategy, entries=entries, unmapped=unmapped,
                context=context, budget=budget, modelProfileRef=model, offset=offset, nextOffset=offset+len(rows),
                passId=parent.get("passId"), dependencies=sorted(set(payload.get("dependencies") or [])),
                priority=payload.get("priority", 0), deadline=payload.get("deadline"),
                sourceVersion=scope["snapshotId"], profileVersion=scope["profileId"], version=1)
    if type(body["priority"]) is not int or not 0 <= body["priority"] <= 100:
        raise ValueError("priority must be between 0 and 100")
    if body["deadline"] is not None and type(body["deadline"]) not in (int, float):
        raise ValueError("invalid deadline")
    for dep in body["dependencies"]:
        get_job(db, binding, dep)
    return dict(job=body, jobId=digest(body), approvalRequired=strategy in LOCAL or axis == "APPROVED")


def obligation_id(body, key):
    return digest([body["sourceVersion"], body["profileVersion"], body["passId"], body["axis"], key])


def ensure_ledger(root, jid, body, policy):
    ledger = ledger_open(root)
    tid = "RQ-" + jid
    pid = "RQPLAN-" + jid
    try:
        if not ledger.db.execute("SELECT 1 FROM plans WHERE plan_id=?", (pid,)).fetchone():
            spec = dict(scope_digest=body["evaluationId"], obligations=[e["key"] for e in body["entries"]],
                input_manifest=body, source_version=body["sourceVersion"], viewpoint_version=body["profileVersion"],
                contract_version="retry-result/1", policy=dict(max_retries=policy["maxAttempts"],
                    wait_seconds=policy["backoffSeconds"]))
            ledger.create_plan(pid, jid, {tid: spec}, dict(snapshot=body["sourceVersion"],
                profile=body["profileVersion"], budget_policy=policy))
        return ledger, tid
    except BaseException:
        ledger.close()
        raise


def attempts(ledger, tid):
    return ledger.db.execute("SELECT COUNT(*) FROM attempts WHERE task_id=?", (tid,)).fetchone()[0]


def budget_usage(db, ledger, binding, body):
    """Count attempts across jobs for each exact pass/axis obligation."""
    prior = {}
    for e in body["entries"]:
        oid = obligation_id(body, e["key"])
        for jid, raw in db.execute("SELECT j.id,j.body FROM members m JOIN jobs j ON j.binding=m.binding AND j.id=m.job "
                                   "WHERE m.binding=? AND m.obligation=?", (binding, oid)):
            prior.setdefault((jid, json.loads(raw)["strategy"]), set()).add(e["key"])
    totals = {e["key"]: [0, 0] for e in body["entries"]}
    for (jid, strategy), keys in prior.items():
        n = attempts(ledger, "RQ-" + jid)
        for key in keys:
            totals[key][0] += n
            if strategy == body["strategy"]:
                totals[key][1] += n
    return totals


def refresh_state(db, binding, jid, state):
    db.execute("UPDATE jobs SET state=? WHERE binding=? AND id=?", (state, binding, jid))
    if state in ("VALIDATED", "CANCELLED", "SUPERSEDED", "STALE", "ESCALATED"):
        db.execute("UPDATE members SET active=0 WHERE binding=? AND job=?", (binding, jid))


def handoff_sources(root, body, remaining):
    from planner_workbench import readonly
    path = check_relative_path(root, ".sael/coverage/identity.sqlite3")
    for suffix in ("-wal", "-shm"):
        check_relative_path(root, ".sael/coverage/identity.sqlite3" + suffix)
    if not path.is_file():
        raise ValueError("source identity store unavailable")
    db = readonly(path)
    try:
        def source(oid, expected):
            row = db.execute("SELECT text FROM occurrences WHERE occurrence_id=? AND content_hash=?",
                             (oid, expected)).fetchone()
            if not row:
                raise ValueError("source content changed")
            return dict(occurrenceId=oid, digest=expected, text=row[0])
        primary = [dict(e, source=source(e["entry"]["occurrenceId"], e["sourceDigest"]))
                   for e in body["entries"] if e["key"] in remaining]
        context = [source(c["occurrenceId"], c.get("digest")) for c in body["context"]
                   if c.get("status") == "AVAILABLE"]
        return primary, context
    finally:
        db.close()


def retry_manifest(root, shard, parent, body, jid, attempt, remaining):
    from run_workbench import structured_manifest
    if parent["taskId"] != body["parentTask"] or parent["inputDigest"] != body["parentInput"]:
        raise ValueError("select the original parent task")
    manifest = structured_manifest(root, shard, parent, attempt)
    manifest.update(taskId="RQ-" + jid, inputDigest=jid, passId=body["passId"])
    manifest["expected"] = {k: v for k, v in manifest["expected"].items() if k in remaining}
    if set(manifest["expected"]) != set(remaining):
        raise ValueError("retry obligations no longer match parent")
    return manifest


def action(root, scope, shard, parent, operation, actor, reason, payload):
    binding = scope_binding(scope)
    db = open_db(root)
    try:
        if operation in ("retry-cancel", "retry-release", "retry-pause", "retry-failure", "retry-submit", "retry-recover"):
            db.execute("BEGIN IMMEDIATE")
        if operation == "retry-catalog":
            return dict(strategies=STRATEGIES, reasons=REASONS, states=STATES)
        if not human(actor) or not reason:
            raise ValueError("human actor and reason required")
        if operation == "retry-change-bind-preview":
            return change_binding_preview(root, scope, shard, parent, actor, reason, payload)
        if operation in ("retry-policy-preview", "retry-policy-save"):
            body = policy_body(payload.get("policy") if operation.endswith("save") else payload)
            pid = digest(body)
            token = digest([binding, pid, actor, reason])
            if operation.endswith("preview"):
                return dict(policyId=pid, previewDigest=token, policy=body)
            if payload.get("previewDigest") != token:
                raise ValueError("policy preview changed")
            db.execute("INSERT OR IGNORE INTO policies VALUES (?,?,?,?,NULL)", (binding, pid, canonical(body), actor))
            return dict(policyId=pid)
        if operation in ("retry-policy-review-preview", "retry-policy-review"):
            pid = payload.get("policyId")
            row = db.execute("SELECT author FROM policies WHERE binding=? AND id=?", (binding, pid)).fetchone()
            if not row or row[0] == actor:
                raise ValueError("independent policy reviewer required")
            token = digest([binding, pid, actor, reason, "REVIEW"])
            if operation.endswith("preview"):
                return dict(previewDigest=token)
            if payload.get("previewDigest") != token:
                raise ValueError("review preview changed")
            db.execute("UPDATE policies SET reviewer=? WHERE binding=? AND id=?", (actor, binding, pid))
            event(db, binding, None, "POLICY_APPROVED", dict(policyId=pid, actor=actor, reason=reason))
            return dict(approved=True)
        if operation in ("retry-plan-preview", "retry-plan-save"):
            p = payload.get("plan") if operation.endswith("save") else payload
            result = plan_batch(root, scope, shard, parent, db, p)
            if "job" not in result:
                return result
            body, jid = result["job"], result["jobId"]
            token = digest([binding, jid, actor, reason])
            if operation.endswith("preview"):
                return dict(**result, previewDigest=token)
            if payload.get("previewDigest") != token or not body["entries"]:
                raise ValueError("plan preview changed or no mapped obligations")
            db.execute("BEGIN IMMEDIATE")
            try:
                if db.execute("SELECT 1 FROM jobs WHERE binding=? AND id=?", (binding, jid)).fetchone():
                    db.commit()
                    return dict(jobId=jid, replayed=True)
                for entry in body["entries"]:
                    oid = obligation_id(body, entry["key"])
                    if db.execute("SELECT 1 FROM members WHERE binding=? AND obligation=? AND active=1",
                                  (binding, oid)).fetchone():
                        raise ValueError("obligation already queued")
                state = ("WAIT_DEPENDENCY" if body["dependencies"] else "WAIT_RESOURCE" if
                         result["approvalRequired"] else "READY")
                db.execute("INSERT INTO jobs VALUES (?,?,?,?,?)", (binding, jid, canonical(body), state, time.time()))
                db.executemany("INSERT INTO members VALUES (?,?,?,1)",
                    [(binding, obligation_id(body, e["key"]), jid) for e in body["entries"]])
                event(db, binding, jid, "PLANNED", dict(actor=actor, reason=reason, state=state))
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return dict(jobId=jid, state=state, unmapped=body["unmapped"])
        if operation == "retry-page":
            offset = payload.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("invalid offset")
            rows = db.execute("SELECT id,state,created,body FROM jobs WHERE binding=? ORDER BY created,id LIMIT 50 OFFSET ?",
                              (binding, offset)).fetchall()
            return dict(jobs=[dict(jobId=i, state=s, created=t, priority=json.loads(b)["priority"]) for i, s, t, b in rows])
        if operation == "retry-ready":
            rows = db.execute("""SELECT j.id,j.created,json_extract(j.body,'$.priority') +
                CAST(MAX(0,?-j.created)/json_extract(p.body,'$.agingSeconds') AS INTEGER) score
                FROM jobs j JOIN policies p ON p.binding=j.binding AND p.id=json_extract(j.body,'$.policyId')
                WHERE j.binding=? AND j.state='READY' ORDER BY score DESC,j.created,j.id LIMIT 50""",
                (time.time(), binding)).fetchall()
            return dict(jobs=[dict(jobId=i, score=s, created=t) for i, t, s in rows])
        if operation == "retry-dispatch":
            rows = db.execute("""SELECT j.id,json_extract(j.body,'$.priority') +
                CAST(MAX(0,?-j.created)/json_extract(p.body,'$.agingSeconds') AS INTEGER) score
                FROM jobs j JOIN policies p ON p.binding=j.binding AND p.id=json_extract(j.body,'$.policyId')
                WHERE j.binding=? AND j.state='READY' AND json_extract(j.body,'$.parentTask')=?
                ORDER BY score DESC,j.created,j.id LIMIT 1""", (time.time(), binding, parent["taskId"])).fetchone()
            if not rows:
                return dict(state="WAIT_RESOURCE", reason="NO_READY_JOB")
            return action(root, scope, shard, parent, "retry-claim", actor, reason, dict(jobId=rows[0]))
        jid = payload.get("jobId")
        body, state, created = get_job(db, binding, jid)
        policy = get_policy(db, binding, body["policyId"])
        if operation == "retry-detail":
            offset = payload.get("offset", 0)
            path = check_relative_path(root, ".sael/coverage/retry-runs.sqlite3")
            recovery = None
            if path.is_file():
                ledger = RunLedger.open_readonly(path)
                try:
                    tid = "RQ-" + jid
                    if ledger.db.execute("SELECT 1 FROM tasks WHERE task_id=?", (tid,)).fetchone():
                        try:
                            current_evaluation(root, scope, body["evaluationId"])
                            current = True
                        except (ValueError, KeyError):
                            current = False
                        dependencies = all(get_job(db, binding, dep)[1] == "VALIDATED"
                                           for dep in body["dependencies"])
                        usage = budget_usage(db, ledger, binding, body)
                        budget = all(total < policy["maxAttempts"] and
                                     same < (policy["maxTransient"] if body["strategy"] == "RETRY_TRANSIENT"
                                             else policy["maxStrategy"])
                                     for total, same in usage.values())
                        recovery = ledger.preview_recovery(tid, {e["key"] for e in body["entries"]},
                            now=time.time(), plan_digest=jid, offset=offset,
                            versions=dict(source_version=body["sourceVersion"],
                                viewpoint_version=body["profileVersion"], contract_version="retry-result/1"),
                            checks=dict(source_current=current, dependencies=dependencies,
                                        budget=budget if ledger.remaining(tid) else True))
                finally:
                    ledger.close()
            return dict(jobId=jid, job=body, state=state, created=created, policy=policy,
                        recovery=recovery)
        if operation in ("retry-cancel", "retry-release"):
            if state == "RUNNING":
                raise ValueError("running job must be paused or recovered first")
            if state in ("VALIDATED", "CANCELLED", "STALE", "SUPERSEDED"):
                raise ValueError("terminal job")
            if operation == "retry-release":
                if state not in ("WAIT_RESOURCE", "WAIT_DEPENDENCY", "PAUSED", "RETRY_WAIT", "PARTIAL"):
                    raise ValueError("job cannot be released")
                not_before = db.execute("SELECT MAX(created) FROM events WHERE binding=? AND job=? AND kind='RETRY_WAIT'",
                                        (binding, jid)).fetchone()[0]
                if not_before and time.time() < not_before + policy["backoffSeconds"]:
                    raise ValueError("backoff has not elapsed")
                for dep in body["dependencies"]:
                    if get_job(db, binding, dep)[1] != "VALIDATED":
                        raise ValueError("dependency not validated")
                state = "READY"
            else:
                state = "CANCELLED"
            refresh_state(db, binding, jid, state)
            event(db, binding, jid, state, dict(actor=actor, reason=reason))
            return dict(jobId=jid, state=state)
        if operation == "retry-handoff":
            current_evaluation(root, scope, body["evaluationId"])
            if body["strategy"] in LOCAL or body["axis"] == "APPROVED":
                raise ValueError("dedicated review or local workbench required")
            if state != "RUNNING":
                raise ValueError("claim job before handoff")
            ledger, tid = ensure_ledger(root, jid, body, policy)
            try:
                remaining = set(ledger.remaining(tid))
                row = ledger.db.execute("SELECT attempt_id,lease_gen,worker,expires FROM tasks WHERE task_id=?", (tid,)).fetchone()
                if row["worker"] != actor or not row["expires"] or row["expires"] <= time.time():
                    raise ValueError("lease owner or expiry mismatch")
                manifest = retry_manifest(root, shard, parent, body, jid, row["attempt_id"], remaining)
            finally:
                ledger.close()
            primary, context = handoff_sources(root, body, remaining)
            package = dict(body, entries=primary, context=context)
            header = dict(type="header", **{k: manifest[k] for k in
                ("contractVersion", "taskId", "attemptId", "scopeDigest", "inputDigest", "passId")})
            return dict(jobId=jid, inputDigest=jid, job=package, contractHeader=header,
                        instruction=INSTRUCTIONS.get(body["strategy"], ""),
                        independentPass=body["strategy"] == "BLIND_REVIEW",
                        externalTransmission=False)
        if operation == "retry-pause":
            if state == "RUNNING":
                ledger, tid = ensure_ledger(root, jid, body, policy)
                try:
                    ledger.expire_leases(time.time(), force=False)
                    row = ledger.db.execute("SELECT state,attempt_id,lease_gen FROM tasks WHERE task_id=?", (tid,)).fetchone()
                    if row["state"] == "RUNNING":
                        ledger.mark_retry_wait(row["attempt_id"], row["lease_gen"], "MANUAL_PAUSE", time.time())
                finally:
                    ledger.close()
            refresh_state(db, binding, jid, "PAUSED")
            event(db, binding, jid, "PAUSED", dict(actor=actor, reason=reason))
            return dict(jobId=jid, state="PAUSED")
        if operation == "retry-recover":
            current_evaluation(root, scope, body["evaluationId"])
            if any(get_job(db, binding, dep)[1] != "VALIDATED" for dep in body["dependencies"]):
                raise ValueError("dependency not validated")
            ledger, tid = ensure_ledger(root, jid, body, policy)
            try:
                report = ledger.recover(time.time(), {tid: {e["key"] for e in body["entries"]}},
                    plan_digests={"RQPLAN-" + jid: jid},
                    current_versions={tid: dict(source_version=body["sourceVersion"],
                        viewpoint_version=body["profileVersion"], contract_version="retry-result/1")})
                if report["problems"] or tid in report["blocked"] or tid in report["stale"]:
                    raise ValueError("recovery requires integrity or scope review")
                row = ledger.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()
                recovered = {"READY": "READY", "PARTIAL": "PARTIAL", "COMPLETE": "VALIDATED",
                             "RETRY_WAIT": "RETRY_WAIT", "FAILED": "ESCALATED"}.get(row["state"])
                if recovered is None:
                    raise ValueError("active lease or unsupported recovery state")
                refresh_state(db, binding, jid, recovered)
                event(db, binding, jid, "RECOVERED", dict(state=recovered, actor=actor, reason=reason))
                return dict(jobId=jid, state=recovered)
            finally:
                ledger.close()
        if operation == "retry-failure":
            if state != "RUNNING":
                raise ValueError("job not running")
            ledger, tid = ensure_ledger(root, jid, body, policy)
            try:
                row = ledger.db.execute("SELECT worker,expires,attempt_id,lease_gen FROM tasks WHERE task_id=?", (tid,)).fetchone()
                if row["worker"] != actor or not row["expires"] or row["expires"] <= time.time() or \
                        row["attempt_id"] != payload.get("attempt") or row["lease_gen"] != payload.get("generation"):
                    raise ValueError("lease owner or expiry mismatch")
                code = payload.get("reasonCode")
                if code not in REASONS:
                    raise ValueError("unknown failure reason")
                ledger.mark_retry_wait(payload.get("attempt"), payload.get("generation"), code, time.time())
                state = "RETRY_WAIT"
                refresh_state(db, binding, jid, state)
                event(db, binding, jid, state, dict(reasonCode=code, actor=actor, reason=reason))
                return dict(jobId=jid, state=state)
            finally:
                ledger.close()
        if operation == "retry-claim":
            current_evaluation(root, scope, body["evaluationId"])
            db.execute("BEGIN IMMEDIATE")
            ledger = None
            try:
                _, state, _ = get_job(db, binding, jid)
                if state not in ("READY", "RETRY_WAIT"):
                    raise ValueError("job not ready")
                if body["strategy"] in LOCAL or body["axis"] == "APPROVED":
                    raise ValueError("local or human strategy requires its dedicated workbench")
                first = db.execute("SELECT MAX(created) FROM events WHERE binding=? AND job=? AND kind='RETRY_WAIT'",
                                   (binding, jid)).fetchone()[0]
                if first and time.time() < first + policy["backoffSeconds"]:
                    raise ValueError("backoff has not elapsed")
                ledger, tid = ensure_ledger(root, jid, body, policy)
                ledger.expire_leases(time.time())
                usage = budget_usage(db, ledger, binding, body)
                if any(total >= policy["maxAttempts"] or
                       same >= (policy["maxTransient"] if body["strategy"] == "RETRY_TRANSIENT" else policy["maxStrategy"])
                       for total, same in usage.values()):
                    refresh_state(db, binding, jid, "ESCALATED")
                    db.commit()
                    return dict(jobId=jid, state="ESCALATED")
                live = ledger.db.execute("SELECT COUNT(*) FROM tasks WHERE state IN ('LEASED','RUNNING','PAUSE_REQUESTED')").fetchone()[0]
                if live >= policy["workers"]:
                    raise ValueError("worker limit reached")
                ts = ledger.db.execute("SELECT state FROM tasks WHERE task_id=?", (tid,)).fetchone()[0]
                if ts in ("PARTIAL", "PAUSED", "RETRY_WAIT", "FAILED"):
                    ledger.requeue(tid, time.time(), "RETRY_WORKBENCH")
                lease = ledger.lease(actor, time.time(), policy["leaseSeconds"], task_id=tid)
                if not lease:
                    raise ValueError("lease unavailable")
                _, att, gen = lease
                ledger.start(att, gen)
                refresh_state(db, binding, jid, "RUNNING")
                event(db, binding, jid, "LEASED", dict(attempt=att, generation=gen, actor=actor))
                db.commit()
                return dict(jobId=jid, attempt=att, generation=gen, inputDigest=jid, state="RUNNING")
            except BaseException:
                db.rollback()
                raise
            finally:
                if ledger:
                    ledger.close()
        if operation == "retry-submit":
            current_evaluation(root, scope, body["evaluationId"])
            ledger, tid = ensure_ledger(root, jid, body, policy)
            try:
                att, gen = payload.get("attempt"), payload.get("generation")
                if payload.get("inputDigest") != jid or state != "RUNNING":
                    raise ValueError("current running input required")
                owner = ledger.db.execute("SELECT task_id,worker,expires,attempt_id,lease_gen FROM tasks WHERE task_id=?", (tid,)).fetchone()
                if not owner or owner["worker"] != actor or owner["expires"] is None or owner["expires"] <= time.time() or \
                        owner["attempt_id"] != att or owner["lease_gen"] != gen:
                    raise ValueError("lease owner or expiry mismatch")
                import ai_structured_output as contract
                raw = payload.get("raw")
                if not isinstance(raw, str) or len(raw.encode("utf8")) > contract.Policy().max_total_bytes:
                    raise ValueError("bounded structured JSONL required")
                remaining = set(ledger.remaining(tid))
                manifest = retry_manifest(root, shard, parent, body, jid, att, remaining)
                inspection = contract.ingest(raw.encode("utf8"), manifest)
                if not inspection["headerValid"] or not inspection["accepted"]:
                    raise ValueError("structured output rejected")
                ledger.db.execute("""CREATE TABLE IF NOT EXISTS retry_checks (
                    attempt TEXT PRIMARY KEY, raw TEXT, digest TEXT, inspection TEXT)""")
                raw_digest = digest(raw)
                prior = ledger.db.execute("SELECT digest FROM retry_checks WHERE attempt=?", (att,)).fetchone()
                if prior and prior[0] != raw_digest:
                    raise ValueError("attempt already has different output")
                ledger.db.execute("INSERT OR IGNORE INTO retry_checks VALUES (?,?,?,?)",
                                  (att, raw, raw_digest, canonical(inspection)))
                allowed = {e["key"]: e for e in body["entries"]}
                staged = {}
                for accepted in inspection["accepted"]:
                    k, record = accepted["obligationId"], accepted["record"]
                    if k not in allowed or k not in remaining or record["disposition"] == "PARTIAL":
                        continue
                    e = allowed[k]
                    value = dict(obligationId=k, inputDigest=jid, outputRecord=record, semanticReview="PENDING",
                        evidence=[dict(occurrenceId=e["entry"]["occurrenceId"], digest=e["sourceDigest"])])
                    staged[k] = canonical(value)
                if not staged:
                    raise ValueError("no complete structured obligations")
                ledger.stage_result(att, staged)
                inp = ledger.db.execute("SELECT input_digest FROM task_inputs WHERE task_id=?", (tid,)).fetchone()[0]
                summary = ledger.commit_result(att, gen, time.time(), manifest_digest=inp,
                    versions=dict(source_version=body["sourceVersion"], viewpoint_version=body["profileVersion"],
                                  contract_version="retry-result/1"),
                    schema=dict(required=["obligationId", "inputDigest", "evidence"]), require_evidence=True)
                state = "PARTIAL" if ledger.remaining(tid) else "VALIDATED"
                refresh_state(db, binding, jid, state)
                event(db, binding, jid, state, dict(summary=summary, actor=actor, reason=reason))
                return dict(jobId=jid, state=state, summary=summary, remaining=ledger.remaining(tid))
            finally:
                ledger.close()
        raise ValueError("unknown retry operation")
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        if db.in_transaction:
            db.commit()
        db.close()
