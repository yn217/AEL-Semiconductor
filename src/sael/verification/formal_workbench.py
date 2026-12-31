"""Source-bound SEC-023 formal checks, independent review and resumable evidence."""
import json
import sqlite3
from importlib.metadata import PackageNotFoundError, version

import ai_task_planner as planner
from combination_workbench import bound_evidence
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path
from formal_solver import solve, type_key, digest, MAX_BATCH_QUERIES
from sael.analysis.formal_control import check_formal_cancel
from formal_obligations import KINDS, query, conjunction, replay, replay_trace, precondition

VERSION = "SEC023-z3-2"


def solver_version():
    try:
        return version("z3-solver")
    except PackageNotFoundError:
        return "unavailable"


def obligation_assumptions(spec, obligation):
    """An explicit empty list means no assumptions; omission uses legacy global scope."""
    assumptions = spec.get("assumptions", [])
    if "assumptionIds" not in obligation:
        return assumptions
    wanted = set(obligation["assumptionIds"])
    return [a for a in assumptions if a["id"] in wanted]


def audit_plan(spec, binding, model_digest, index=None):
    if index is not None and (type(index) is not int or not 0 <= index < len(spec["obligations"])):
        raise ValueError("invalid obligation index")
    assumptions = spec.get("assumptions", []) if index is None else obligation_assumptions(spec, spec["obligations"][index])
    token = [binding, model_digest, "ASSUMPTION_AUDIT"]
    if index is not None:
        token.append(index)
    return dict(modelDigest=model_digest, index=index, assumptions=assumptions,
                timeoutMs=spec.get("timeoutMs", 1000), resourceLimit=spec.get("resourceLimit"), approximation=spec["approximation"],
                previewDigest=digest(token))


def retry_plan(spec, binding, model_digest, index, result, attempt):
    if type(index) is not int or not 0 <= index < len(spec["obligations"]):
        raise ValueError("invalid obligation index")
    if not result or (result.get("result") in ("SAT", "UNSAT") and
                      not (result.get("result") == "SAT" and result.get("replay") == "UNKNOWN")):
        raise ValueError("only undecided results can be retried")
    return dict(modelDigest=model_digest, index=index, obligation=spec["obligations"][index],
                previousResult=result.get("result"), assumptions=spec.get("assumptions", []),
                timeoutMs=spec.get("timeoutMs", 1000), resourceLimit=spec.get("resourceLimit"), approximation=spec["approximation"],
                previewDigest=digest([binding, model_digest, index, digest(result), attempt, "RETRY"]))


def sensitivity_plan(spec, binding, model_digest, index, assumption_id):
    if type(index) is not int or not 0 <= index < len(spec["obligations"]):
        raise ValueError("invalid obligation index")
    obligation = spec["obligations"][index]
    if obligation["kind"] == "REPLAY":
        raise ValueError("assumption sensitivity does not support replay obligations")
    assumption = next((a for a in obligation_assumptions(spec, obligation) if a["id"] == assumption_id), None)
    if assumption is None:
        raise ValueError("unknown assumption")
    return dict(index=index, assumption=assumption, obligation=obligation,
                previewDigest=digest([binding, model_digest, index, assumption_id, "WITHOUT"]))


def prepare(root, scope, spec):
    if not isinstance(spec, dict):
        raise ValueError("formal model required")
    evidence = bound_evidence(root, scope, spec.get("evidence", []))
    def refs(item):
        r = item.get("evidenceRefs")
        if not isinstance(r, list) or not r or any(x not in evidence for x in r):
            raise ValueError("source evidence required")
    types = spec.get("types")
    if not isinstance(types, dict) or not 1 <= len(types) <= 2048:
        raise ValueError("invalid typed symbols")
    for n, t in types.items():
        if not isinstance(n, str) or not n or n.startswith("next."):
            raise ValueError("invalid symbol")
        type_key(t)
    assumptions = spec.get("assumptions", [])
    if not isinstance(assumptions, list) or len(assumptions) > 256:
        raise ValueError("invalid assumptions")
    ids = set()
    for a in assumptions:
        refs(a)
        if a.get("id") in ids or not a.get("id") or a.get("origin") not in ("EXPLICIT", "ASSUMPTION", "ENVIRONMENT", "RTL"):
            raise ValueError("invalid assumption")
        ids.add(a["id"])
        if not isinstance(a.get("expression"), dict):
            raise ValueError("assumption expression required")
    obligations = spec.get("obligations")
    if not isinstance(obligations, list) or not 1 <= len(obligations) <= 5000:
        raise ValueError("invalid obligations")
    ids = set()
    for o in obligations:
        refs(o)
        if not o.get("id") or o["id"] in ids or o.get("kind") not in KINDS:
            raise ValueError("invalid obligation")
        ids.add(o["id"])
        if "assumptionIds" in o:
            refs_list = o["assumptionIds"]
            if (not isinstance(refs_list, list) or any(not isinstance(x, str) for x in refs_list)
                    or len(set(refs_list)) != len(refs_list)
                    or not set(refs_list) <= {a["id"] for a in assumptions}):
                raise ValueError("invalid obligation assumption scope")
        if o.get("origin") not in ("EXPLICIT", "DERIVED", "ASSUMPTION"):
            raise ValueError("explicit origin required")
        if o.get("mode", "STATIC") not in ("STATIC", "BMC"):
            raise ValueError("invalid mode")
        if o.get("mode") == "BMC":
            if o.get("checkScope", "ALL_PREFIXES") not in ("ALL_PREFIXES", "FINAL"):
                raise ValueError("invalid BMC check scope")
            if type(o.get("bound")) is not int or not 0 <= o["bound"] <= 64 or not o.get("state") or \
                    any(n not in types for n in o["state"]) or not all(k in o for k in ("initial", "transition", "bad", "clockDomain")):
                raise ValueError("bounded model and clock domain required")
            if not isinstance(o.get("clockDomain"), str) or not o["clockDomain"] or o.get("crossDomain"):
                raise ValueError("CDC scheduler unsupported")
        elif o["kind"] == "REPLAY":
            if not isinstance(o.get("expression"), dict) or not isinstance(o.get("witness"), dict):
                raise ValueError("replay expression and witness required")
        elif o["kind"] != "REPLAY":
            query(o["kind"], o.get("terms"))
    timeout = spec.get("timeoutMs", 1000)
    if type(timeout) is not int or not 1 <= timeout <= 30000:
        raise ValueError("invalid timeout")
    limit = spec.get("resourceLimit")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 2**31 - 1):
        raise ValueError("invalid solver resource limit")
    if spec.get("approximation") not in ("EXACT", "OVER", "UNDER", "UNKNOWN"):
        raise ValueError("model approximation required")
    prepared = dict(spec, evidence=evidence, generator=VERSION, solverVersion=solver_version())
    if "translationManifest" in prepared:
        from formal_translation_audit import audit
        audit(prepared)  # Validate declarations before binding the model digest.
    return prepared


def execute(spec, obligation):
    assumptions = [a["expression"] for a in obligation_assumptions(spec, obligation)]
    base = dict(types=spec["types"], assumptions=assumptions, timeoutMs=spec.get("timeoutMs", 1000),
                resourceLimit=spec.get("resourceLimit"))
    # Inconsistent assumptions invalidate derived conclusions.
    consistent = solve(dict(base, kind="static", query=conjunction([])))
    if consistent["result"] != "SAT":
        return dict(result="BLOCKED", reason="assumptions not established satisfiable", consistency=consistent)
    o = obligation
    if o["kind"] == "REPLAY":
        check = replay(o["expression"], spec["types"], o.get("witness", {}))
        return dict(result="REPLAY", replay=check, interpretation="independent scalar evaluation")
    if o.get("mode") == "BMC":
        initial = solve(dict(base, kind="static", query=o["initial"]))
        if initial["result"] != "SAT":
            return dict(result="BLOCKED", reason="initial condition not satisfiable", initial=initial)
        request = dict(base, kind="bmc", **{k: o[k] for k in ("bound", "state", "initial", "transition", "bad")})
        request["checkScope"] = o.get("checkScope", "ALL_PREFIXES")
        result = solve(request)
        if result["result"] == "SAT":
            result["replay"] = replay_trace(request, result["witness"])
        result["interpretation"] = bounded_interpretation(o["kind"], result["result"], request["checkScope"])
        reconcile_replay(result)
    else:
        expression = query(o["kind"], o["terms"])
        if o["kind"] == "IMPLICATION":
            pre = solve(dict(base, kind="static", query=precondition(o["kind"], o["terms"])))
            if pre["result"] != "SAT":
                return dict(result="BLOCKED", reason="antecedent not established; vacuity candidate", precondition=pre)
        if o["kind"] == "EFFECT_CONFLICT":
            overlap = precondition(o["kind"], o["terms"])
            pre = solve(dict(base, kind="static", query=overlap))
            if pre["result"] != "SAT":
                return dict(result="BLOCKED", reason="overlap not established", precondition=pre)
        result = solve(dict(base, kind="static", query=expression))
        if result["result"] == "SAT":
            result["replay"] = replay(conjunction(assumptions + [expression]), spec["types"], result["witness"])
        result["interpretation"] = interpretation(o["kind"], result["result"])
        reconcile_replay(result)
    result["resourceLimit"] = spec.get("resourceLimit")
    result["timeoutMs"] = spec.get("timeoutMs", 1000)
    result["approximation"] = spec["approximation"]
    result["modelReview"] = "APPROVED_MAPPING"
    result["certificate"] = "NOT_AVAILABLE"
    from formal_translation_audit import result_applicability
    result["applicability"] = result_applicability(spec, result)
    return result


def reconcile_replay(result):
    """Keep the solver report, but never interpret an unverified witness as confirmed."""
    if result.get("result") != "SAT" or result.get("replay") == "CONFIRMED":
        return
    result["solverResult"] = "SAT"
    result["interpretation"] = "UNDECIDED"
    if result.get("replay") == "MISMATCH":
        result["result"] = "ERROR"
        result["reason"] = "solver witness failed independent replay"
    else:
        result["reason"] = "solver witness could not be independently replayed"


def interpretation(kind, status):
    if status not in ("SAT", "UNSAT"):
        return "UNDECIDED"
    if kind in ("SAT", "INITIAL", "STATE_REACH", "TRANSITION_REACH", "SEQUENCE", "ASSUMPTIONS", "VACUITY"):
        return "MODEL_SATISFIABLE" if status == "SAT" else "MODEL_UNSATISFIABLE"
    if kind in ("OVERLAP", "EXCLUSION", "PRIORITY"):
        return "OVERLAP_CANDIDATE" if status == "SAT" else "NO_OVERLAP_IN_MODEL"
    meanings = {
        "EQUIVALENCE": ("MODEL_DIFFERENCE", "EQUIVALENT_IN_MODEL"),
        "GAP": ("UNCOVERED_CONDITION_CANDIDATE", "NO_GAP_IN_MODEL"),
        "EFFECT_CONFLICT": ("EFFECT_CONFLICT_CANDIDATE", "NO_EFFECT_CONFLICT_IN_MODEL"),
        "IMPLICATION": ("MODEL_COUNTEREXAMPLE", "IMPLICATION_HOLDS_IN_MODEL"),
        "FORBIDDEN": ("FORBIDDEN_STATE_CANDIDATE", "NO_FORBIDDEN_STATE_IN_MODEL"),
        "BOUNDARY": ("BOUNDARY_CANDIDATE", "NO_BOUNDARY_VIOLATION_IN_MODEL"),
        "OVERFLOW": ("OVERFLOW_CANDIDATE", "NO_OVERFLOW_IN_MODEL"),
        "INVARIANT": ("MODEL_COUNTEREXAMPLE", "NO_VIOLATION_IN_MODEL"),
        "LATENCY": ("LATENCY_CANDIDATE", "NO_LATENCY_VIOLATION_IN_MODEL"),
    }
    if kind in meanings:
        return meanings[kind][0 if status == "SAT" else 1]
    return "DIFFERENCE_OR_GAP_CANDIDATE" if status == "SAT" else "NO_DIFFERENCE_IN_MODEL"


def bounded_interpretation(kind, status, check_scope="ALL_PREFIXES"):
    """A reachable target is a witness, and a bounded absence is not an unbounded proof."""
    if status not in ("SAT", "UNSAT"):
        return "UNDECIDED"
    if check_scope == "FINAL" and status == "UNSAT":
        if kind in ("STATE_REACH", "TRANSITION_REACH", "SEQUENCE", "INITIAL", "SAT", "VACUITY", "ASSUMPTIONS"):
            return "TARGET_NOT_REACHED_AT_BOUND"
        if kind in ("INVARIANT", "IMPLICATION", "FORBIDDEN", "BOUNDARY", "OVERFLOW"):
            return "NO_COUNTEREXAMPLE_AT_BOUND"
    if kind in ("STATE_REACH", "TRANSITION_REACH", "SEQUENCE", "INITIAL", "SAT", "VACUITY", "ASSUMPTIONS"):
        return "BOUNDED_TARGET_REACHED" if status == "SAT" else "TARGET_NOT_REACHED_WITHIN_BOUND"
    if kind in ("INVARIANT", "IMPLICATION", "FORBIDDEN", "BOUNDARY", "OVERFLOW"):
        return "MODEL_COUNTEREXAMPLE" if status == "SAT" else "NO_COUNTEREXAMPLE_WITHIN_BOUND"
    return "BOUNDED_QUERY_WITNESS" if status == "SAT" else "BOUNDED_QUERY_UNSAT"


def execute_static_batch(spec, obligations):
    """Share background constraints and check preconditions before interpreting results."""
    if any("assumptionIds" in o for o in obligations):
        # Scoped obligations must never share a solver background accidentally.
        return [dict(execute(spec, o), assumptionIds=[a["id"] for a in obligation_assumptions(spec, o)])
                for o in obligations]
    base = dict(types=spec["types"], assumptions=[a["expression"] for a in spec.get("assumptions", [])],
                timeoutMs=spec.get("timeoutMs", 1000), resourceLimit=spec.get("resourceLimit"), kind="batch")
    queries = [conjunction([])]
    positions = []
    for o in obligations:
        if o["kind"] == "REPLAY" or o.get("mode") == "BMC":
            positions.append(None)
            continue
        pre = precondition(o["kind"], o["terms"])
        p = len(queries) if pre is not None else None
        if pre is not None:
            queries.append(pre)
        positions.append((p, len(queries)))
        queries.append(query(o["kind"], o["terms"]))
    results = []
    for offset in range(0, len(queries), MAX_BATCH_QUERIES):
        part = queries[offset:offset + MAX_BATCH_QUERIES]
        batch = solve(dict(base, queries=part))
        if batch.get("result") != "BATCH" or len(batch.get("items", [])) != len(part):
            return [dict(result="BLOCKED", reason="solver batch unavailable", diagnostic=batch) for _ in obligations]
        results.extend(batch["items"])
    from formal_translation_audit import audit, result_applicability
    translation = audit(spec)
    out = []
    for o, pos in zip(obligations, positions):
        if pos is None:
            out.append(dict(execute(spec, o), assumptionIds=[a["id"] for a in obligation_assumptions(spec, o)]))
            continue
        pre, idx = pos
        if results[0]["result"] != "SAT":
            out.append(dict(result="BLOCKED", reason="assumptions not established satisfiable", consistency=results[0]))
            continue
        if pre is not None and results[pre]["result"] != "SAT":
            out.append(dict(result="BLOCKED", reason="antecedent or overlap not established", precondition=results[pre]))
            continue
        r = results[idx]
        if r["result"] == "SAT":
            r["replay"] = replay(conjunction(base["assumptions"] + [queries[idx]]), spec["types"], r["witness"])
        r.update(interpretation=interpretation(o["kind"], r["result"]), approximation=spec["approximation"],
                 modelReview="APPROVED_MAPPING", certificate="NOT_AVAILABLE",
                 assumptionIds=[a["id"] for a in obligation_assumptions(spec, o)])
        reconcile_replay(r)
        r["applicability"] = result_applicability(spec, r, translation)
        out.append(r)
    return out


def mark_what_if(result):
    """A changed assumption invalidates approval of the original model."""
    result = dict(result, modelReview="WHAT_IF_UNAPPROVED")
    applicability = result.get("applicability")
    if isinstance(applicability, dict):
        result["applicability"] = dict(applicability,
            modelUsage=applicability.get("modelUsage", applicability.get("usage")),
            usage="WHAT_IF_UNAPPROVED", unbounded=False)
    return result


def action(root, scope, operation, actor, reason, payload):
    binding = scope_binding(scope)
    rel = ".sael/coverage/formal.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS models(binding TEXT,digest TEXT,body TEXT,author TEXT,reason TEXT,PRIMARY KEY(binding,digest));
          CREATE TABLE IF NOT EXISTS approvals(binding TEXT,digest TEXT,reviewer TEXT,reason TEXT,PRIMARY KEY(binding,digest));
          CREATE TABLE IF NOT EXISTS results(binding TEXT,model TEXT,ordinal INTEGER,cachekey TEXT,body TEXT,PRIMARY KEY(binding,model,ordinal));
          CREATE INDEX IF NOT EXISTS formal_cache ON results(binding,model,cachekey);
          CREATE TABLE IF NOT EXISTS attempts(binding TEXT,model TEXT,ordinal INTEGER,attempt INTEGER,body TEXT,
            PRIMARY KEY(binding,model,ordinal,attempt));
          CREATE TABLE IF NOT EXISTS diagnostics(binding TEXT,model TEXT,ordinal INTEGER,body TEXT,
            PRIMARY KEY(binding,model,ordinal));
          CREATE TABLE IF NOT EXISTS assumption_audits(binding TEXT,model TEXT,engine TEXT,body TEXT,
            PRIMARY KEY(binding,model,engine));
          CREATE TABLE IF NOT EXISTS sensitivity_runs(binding TEXT,model TEXT,token TEXT,body TEXT,
            PRIMARY KEY(binding,model,token));
          CREATE TABLE IF NOT EXISTS result_reviews(binding TEXT,model TEXT,ordinal INTEGER,revision INTEGER,body TEXT,
            PRIMARY KEY(binding,model,ordinal,revision));
        """)
        if operation == "formal-evidence-preview":
            return dict(evidence=bound_evidence(root, scope, payload.get("evidence", [])))
        if operation in ("formal-preview", "formal-save"):
            spec = prepare(root, scope, payload.get("spec") if operation == "formal-save" else payload)
            dg = digest(spec)
            token = digest([binding, dg, actor, reason])
            if operation == "formal-preview":
                return dict(previewDigest=token, modelDigest=dg, obligations=len(spec["obligations"]))
            if payload.get("previewDigest") != token:
                raise ValueError("formal model preview changed")
            db.execute("INSERT OR IGNORE INTO models VALUES (?,?,?,?,?)", (binding, dg, json.dumps(spec), actor, reason))
            return dict(modelDigest=dg)
        dg = payload.get("modelDigest")
        row = db.execute("SELECT body,author FROM models WHERE binding=? AND digest=?", (binding, dg)).fetchone()
        if not row:
            raise ValueError("formal model unavailable or stale")
        spec = json.loads(row[0])
        if digest(spec) != dg:
            raise ValueError("formal model digest mismatch")
        if (spec.get("generator") != VERSION or spec.get("solverVersion") != solver_version()) \
                and operation not in ("formal-page", "formal-detail"):
            raise ValueError("formal model engine changed; prepare and approve a new revision")
        if operation in ("formal-approve-preview", "formal-approve"):
            if actor == row[1]:
                raise ValueError("independent reviewer required")
            token = digest([binding, dg, actor, reason, "APPROVE"])
            if operation == "formal-approve-preview":
                from formal_translation_audit import summary
                return dict(previewDigest=token, approximation=spec["approximation"], obligations=len(spec["obligations"]),
                            translationAudit=summary(spec))
            if payload.get("previewDigest") != token:
                raise ValueError("formal approval preview changed")
            db.execute("INSERT OR IGNORE INTO approvals VALUES (?,?,?,?)", (binding, dg, actor, reason))
            return dict(approved=True)
        if operation == "formal-assumption-audit":
            index = payload.get("index")
            plan = audit_plan(spec, binding, dg, index)
            if "previewDigest" in payload and payload["previewDigest"] != plan["previewDigest"]:
                raise ValueError("formal assumption audit preview changed")
            from importlib.metadata import version, PackageNotFoundError
            try:
                engine = VERSION + ":assumption-audit-2:" + version("z3-solver")
            except PackageNotFoundError:
                engine = VERSION + ":assumption-audit-2:unavailable"
            if index is not None:
                engine += ":obligation:" + str(index)
            cached = db.execute("SELECT body FROM assumption_audits WHERE binding=? AND model=? AND engine=?",
                                (binding, dg, engine)).fetchone()
            if cached:
                return dict(json.loads(cached[0]), reused=True)
            assumptions = plan["assumptions"]
            base = dict(types=spec["types"], assumptions=[a["expression"] for a in assumptions],
                        timeoutMs=spec.get("timeoutMs", 1000), resourceLimit=spec.get("resourceLimit"),
                        kind="static", query=conjunction([]))
            result = solve(base)
            core, sensitivity, diagnostic_status = [], [], None
            assumption_status = result.get("assumptionStatus", "unknown")
            if assumption_status == "inconsistent" and len(assumptions) <= 16:
                diagnostic = solve(dict(base, kind="diagnose"))
                diagnostic_status = diagnostic.get("result")
                core = [assumptions[i]["id"] for i in diagnostic.get("coreIndices", [])]
                sensitivity = [dict(id=a["id"], without=s) for a, s in
                               zip(assumptions, diagnostic.get("sensitivity", []))]
            # This audit asks whether the background itself is satisfiable.
            # The ordinary query is blocked when that background is inconsistent.
            audit_result = "UNSAT" if assumption_status == "inconsistent" else result["result"]
            report = dict(result=audit_result, solverResult=result["result"], assumptionStatus=assumption_status,
                          solver=result.get("solver"), inputDigest=result.get("inputDigest"),
                          assumptionIds=[a["id"] for a in assumptions], core=core, coreIsMinimal=False,
                          sensitivity=sensitivity, sensitivityLimited=len(assumptions)>16,
                          diagnosticStatus=diagnostic_status,
                          index=index, actor=actor, reason=reason, engine=engine, reused=False)
            # Timeouts, missing solvers and incomplete diagnostics must be retryable.
            cacheable = ((audit_result == "SAT" and assumption_status == "consistent") or
                         (audit_result == "UNSAT" and diagnostic_status == "UNSAT" and
                          len(sensitivity) == len(assumptions) and
                          all(x["without"] in ("SAT", "UNSAT") for x in sensitivity)))
            if cacheable:
                db.execute("INSERT OR IGNORE INTO assumption_audits VALUES (?,?,?,?)",
                           (binding, dg, engine, json.dumps(report)))
            return report
        if not db.execute("SELECT 1 FROM approvals WHERE binding=? AND digest=?", (binding, dg)).fetchone():
            raise ValueError("formal model approval required")
        if operation in ("formal-result-review-preview", "formal-result-review"):
            from . import formal_result_review as review
            index, decision = payload.get("index"), payload.get("decision")
            if type(index) is not int or not 0 <= index < len(spec["obligations"]):
                raise ValueError("Invalid formal result index")
            if operation == "formal-result-review-preview":
                return review.plan(db, binding, dg, index, actor, reason, decision)
            return review.commit(db, binding, dg, index, actor, reason, decision, payload.get("previewDigest"))
        if operation == "formal-sensitivity":
            i, aid = payload.get("index"), payload.get("assumptionId")
            plan = sensitivity_plan(spec, binding, dg, i, aid)
            token = plan["previewDigest"]
            if payload.get("previewDigest") != token:
                raise ValueError("formal sensitivity preview changed")
            original = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?",
                                  (binding, dg, i)).fetchone()
            if not original:
                raise ValueError("run the original obligation first")
            cached = db.execute("SELECT body FROM sensitivity_runs WHERE binding=? AND model=? AND token=?",
                                (binding, dg, token)).fetchone()
            if cached:
                report = json.loads(cached[0])
                return dict(report, without=mark_what_if(report["without"]), reused=True)
            draft = dict(spec, assumptions=[a for a in spec.get("assumptions", []) if a["id"] != aid])
            obligation = dict(spec["obligations"][i])
            if "assumptionIds" in obligation:
                obligation["assumptionIds"] = [x for x in obligation["assumptionIds"] if x != aid]
            # BMC must retain the original bound, transition relation and
            # check scope. Execute the bounded query with only the selected
            # assumption removed; the result remains an unapproved what-if.
            result = (execute(draft, obligation) if obligation.get("mode") == "BMC"
                      else execute_static_batch(draft, [obligation])[0])
            result = mark_what_if(result)
            report = dict(original=json.loads(original[0]), without=result, removedAssumption=aid,
                          modelDigest=dg, index=i, actor=actor, reason=reason, reused=False)
            db.execute("INSERT OR IGNORE INTO sensitivity_runs VALUES (?,?,?,?)", (binding, dg, token, json.dumps(report)))
            return report
        if operation == "formal-run":
            size = payload.get("size", 1)
            if type(size) is not int or not 1 <= size <= 4:
                raise ValueError("invalid chunk size")
            # Serialize writers to prevent duplicate work after interruption.
            db.execute("BEGIN IMMEDIATE")
            try:
                done = db.execute("SELECT COUNT(*) FROM results WHERE binding=? AND model=?", (binding, dg)).fetchone()[0]
                if "previewDigest" in payload and (size != 1 or done >= len(spec["obligations"]) or
                        payload["previewDigest"] != digest([binding, dg, done, "RUN"])):
                    raise ValueError("formal run preview changed")
                pending, keys, fresh, freshkeys = [], [], [], []
                engine_solver_version = solver_version()
                for o in spec["obligations"][done:done+size]:
                    semantic = {k: v for k, v in o.items() if k not in ("id", "evidenceRefs", "origin")}
                    key = digest([VERSION, engine_solver_version, dg, semantic])
                    cached = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND cachekey=? LIMIT 1",
                                        (binding, dg, key)).fetchone()
                    old = json.loads(cached[0]) if cached else None
                    if old and old.get("result") not in ("SAT", "UNSAT"):
                        old = None
                    keys.append(key)
                    pending.append(old)
                    if old is None and key not in freshkeys:
                        fresh.append(o)
                        freshkeys.append(key)
                computed = dict(zip(freshkeys, execute_static_batch(spec, fresh))) if fresh else {}
                check_formal_cancel()
                for j, (key, result) in enumerate(zip(keys, pending)):
                    i = done + j
                    result = result if result is not None else computed[key]
                    db.execute("INSERT INTO results VALUES (?,?,?,?,?)",
                               (binding, dg, i, key, json.dumps(result)))
                check_formal_cancel()
                db.commit()
            except BaseException:
                db.rollback()
                raise
        elif operation == "formal-retry":
            i = payload.get("index")
            if type(i) is not int or not 0 <= i < len(spec["obligations"]):
                raise ValueError("invalid obligation index")
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?", (binding, dg, i)).fetchone()
                if not row or json.loads(row[0]).get("result") in ("SAT", "UNSAT"):
                    raise ValueError("only undecided results can be retried")
                attempt = db.execute("SELECT COUNT(*) FROM attempts WHERE binding=? AND model=? AND ordinal=?", (binding, dg, i)).fetchone()[0]
                if "previewDigest" in payload and payload["previewDigest"] != retry_plan(
                        spec, binding, dg, i, json.loads(row[0]), attempt)["previewDigest"]:
                    raise ValueError("formal retry preview changed")
                db.execute("INSERT INTO attempts VALUES (?,?,?,?,?)", (binding, dg, i, attempt, row[0]))
                result = execute_static_batch(spec, [spec["obligations"][i]])[0]
                db.execute("UPDATE results SET body=? WHERE binding=? AND model=? AND ordinal=?",
                           (json.dumps(result), binding, dg, i))
                db.commit()
            except BaseException:
                db.rollback()
                raise
        elif operation == "formal-detail":
            i = payload.get("index")
            if type(i) is not int or not 0 <= i < len(spec["obligations"]):
                raise ValueError("invalid obligation index")
            r = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?", (binding, dg, i)).fetchone()
            o = spec["obligations"][i]
            d = db.execute("SELECT body FROM diagnostics WHERE binding=? AND model=? AND ordinal=?", (binding, dg, i)).fetchone()
            return dict(obligation=o, result=json.loads(r[0]) if r else None,
                        evidence={k: spec["evidence"][k] for k in o["evidenceRefs"]},
                        diagnostics=json.loads(d[0]) if d else None)
        elif operation == "formal-diagnose":
            i = payload.get("index")
            if type(i) is not int or not 0 <= i < len(spec["obligations"]):
                raise ValueError("invalid obligation index")
            o = spec["obligations"][i]
            if o.get("mode") == "BMC" or o["kind"] == "REPLAY":
                raise ValueError("diagnosis supports static queries only")
            if not db.execute("SELECT 1 FROM results WHERE binding=? AND model=? AND ordinal=?", (binding, dg, i)).fetchone():
                raise ValueError("run the obligation first")
            result = solve(dict(kind="diagnose", types=spec["types"],
                assumptions=[a["expression"] for a in obligation_assumptions(spec, o)],
                query=query(o["kind"], o["terms"]), timeoutMs=spec.get("timeoutMs", 1000),
                resourceLimit=spec.get("resourceLimit")))
            result["assumptionIds"] = [a["id"] for a in obligation_assumptions(spec, o)]
            db.execute("INSERT OR REPLACE INTO diagnostics VALUES (?,?,?,?)", (binding, dg, i, json.dumps(result)))
        elif operation != "formal-page":
            raise ValueError("unknown formal operation")
        offset = payload.get("offset", 0)
        if type(offset) is not int or not 0 <= offset <= len(spec["obligations"]):
            raise ValueError("invalid offset")
        rows = db.execute("SELECT ordinal,body FROM results WHERE binding=? AND model=? AND ordinal>=? AND ordinal<? ORDER BY ordinal",
                          (binding, dg, offset, offset+50)).fetchall()
        results = {i: json.loads(b) for i, b in rows}
        count = db.execute("SELECT COUNT(*) FROM results WHERE binding=? AND model=?", (binding, dg)).fetchone()[0]
        items = []
        for i in range(offset, min(offset+50, len(spec["obligations"]))):
            o, r = spec["obligations"][i], results.get(i, {})
            items.append(dict(index=i, id=o["id"], kind=o["kind"], result=r.get("result", "NOT_RUN"),
                              interpretation=r.get("interpretation"), replay=r.get("replay") if isinstance(r.get("replay"), str) else None))
        return dict(items=items, completed=count, total=len(spec["obligations"]), offset=offset)
    finally:
        db.close()
