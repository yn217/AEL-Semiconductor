"""Source-bound SEC-026 completion gates. No client-supplied gate counts or verdicts."""
import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timezone

import completion_gate as gate
import coverage_workbench as coverage
from coverage_sources import describe
from combination_workbench import bound_evidence
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path
from ai_task_planner import digest

VERSION = "SEC026-1"
# Each tuple is a required metric and axis. Missing bindings remain UNKNOWN.
RULES = {
    3: [("COV-002", "PROCESSED")], 4: [("COV-002", "PROCESSED")],
    6: [("COV-004", "PROCESSED")], 7: [("COV-005", "PROCESSED")],
    9: [("COV-006", "DEFINED")], 10: [("COV-007", "APPROVED")],
    11: [("COV-008", "APPROVED")], 12: [("COV-009", "PROCESSED")],
    13: [("COV-010", "APPROVED")], 14: [("COV-011", "APPROVED")],
    15: [("COV-012", "APPROVED")], 16: [("COV-013", "APPROVED")],
    17: [("COV-014", "PROCESSED")], 18: [("COV-015", "PROCESSED")],
    19: [("COV-016", "PROCESSED")], 20: [("COV-017", "PROCESSED")],
    21: [("COV-018", "PROCESSED")], 22: [("COV-019", "DECIDED"), ("COV-019", "EXECUTED")],
    23: [("COV-019", "APPROVED")], 24: [("COV-020", "PROCESSED")],
    25: [("COV-021", "APPROVED")], 26: [("COV-022", "APPROVED")],
    27: [("COV-023", "APPROVED")], 28: [("COV-024", "PASS"), ("COV-024", "EXECUTED")],
}
HARD = {1, 2, 5, 8, 23, 29, 30}
FINITE = {17, 18, 19, 20, 21, 22}


def gid(n):
    return f"GATE-{n:03d}"


def number(g):
    return int(g.split("-")[1])


def db_open(root):
    rel = ".sael/coverage/completion.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS policies(binding TEXT,id TEXT,body TEXT,author TEXT,PRIMARY KEY(binding,id));
      CREATE TABLE IF NOT EXISTS policy_reviews(binding TEXT,id TEXT,reviewer TEXT,reason TEXT,PRIMARY KEY(binding,id));
      CREATE TABLE IF NOT EXISTS evaluations(binding TEXT,id TEXT,policy TEXT,body TEXT,manifest TEXT,created REAL,
        PRIMARY KEY(binding,id));
      CREATE TABLE IF NOT EXISTS approvals(binding TEXT,evaluation TEXT,actor TEXT,reason TEXT,created REAL,
        PRIMARY KEY(binding,evaluation));
      CREATE TABLE IF NOT EXISTS manifests(binding TEXT,evaluation TEXT,body TEXT,PRIMARY KEY(binding,evaluation));
      CREATE TABLE IF NOT EXISTS exceptions(binding TEXT,id TEXT,policy TEXT,input TEXT,body TEXT,author TEXT,
        reviewer TEXT,reviewReason TEXT,PRIMARY KEY(binding,id));
    """)
    return db


def file_digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def policy_body(root, scope, data):
    if not isinstance(data, dict) or data.get("stage") not in gate.STAGES or not data.get("revision"):
        raise ValueError("stage and policy revision required")
    bindings = data.get("metrics") or {}
    required = gate.stage_gates(data["stage"])
    for g, ids in bindings.items():
        if g not in required or number(g) not in RULES or not isinstance(ids, list) or len(ids) != len(RULES[number(g)]):
            raise ValueError("invalid gate metric binding")
        if any(not isinstance(i, str) or not i for i in ids):
            raise ValueError("snapshot IDs required")
    limits = data.get("bounds") or {}
    if any(g not in required or number(g) not in FINITE or not isinstance(v, dict) or not v.get("basis")
           for g, v in limits.items()):
        raise ValueError("invalid declared exploration boundary")
    permitted = {"POLICY_BOUNDED", "DECLARED_TRANSITIONS_ONLY", "FINITE_PATH_POLICY", "DECLARED_MODEL_SCOPE_ONLY"}
    for g, limit in limits.items():
        if limit.get("snapshotIds") != bindings.get(g) or not limit.get("mode") or \
                set(limit.get("acceptedBlockers", [])) - permitted:
            raise ValueError("boundary must bind exact snapshots and supported limits")
    artifacts = data.get("artifacts") or []
    if not isinstance(artifacts, list) or any(not all(a.get(k) for k in ("path", "sha256", "kind")) for a in artifacts):
        raise ValueError("artifact digests required")
    for a in artifacts:
        check_relative_path(root, a["path"])
        if not re.fullmatch(r"[0-9a-f]{64}", a["sha256"]) or a["kind"] not in {"RTL", "TEST", "CHECKER", "RUN", "OTHER"}:
            raise ValueError("invalid artifact digest or kind")
    exceptions = data.get("exceptionGates") or []
    if not isinstance(exceptions, list) or any(g not in required or number(g) in HARD for g in exceptions):
        raise ValueError("hard gates cannot be waived")
    scoped = data.get("scopeBindings") or {}
    for g, item in scoped.items():
        if g not in required or number(g) not in RULES or not isinstance(item, dict) or not item.get("basis") or \
                item.get("snapshotIds") != bindings.get(g) or set(item.get("acceptedBlockers", [])) - permitted:
            raise ValueError("invalid scoped metric binding")
    empty = {}
    for g, e in (data.get("emptySets") or {}).items():
        if g not in required or not e.get("basis") or not e.get("snapshotId"):
            raise ValueError("empty set basis required")
        evidence = bound_evidence(root, scope, e.get("evidence", []))
        if not evidence:
            raise ValueError("empty set source evidence required")
        empty[g] = dict(basis=e["basis"], snapshotId=e["snapshotId"], evidenceRefs=sorted(evidence))
    return dict(stage=data["stage"], revision=data["revision"], metrics=bindings, bounds=limits, artifacts=artifacts,
                exceptionGates=exceptions, emptySets=empty, scopeBindings=scoped,
                scopeId=scope["coverageScopeId"], evaluator=VERSION)


def metric_gate(root, scope, cdb, binding, n, ids, policy):
    """Evaluate indexed membership, never a caller's claimed counts."""
    if len(ids) != len(RULES[n]):
        return dict(status="UNKNOWN", reasons=["METRIC_BINDING_MISSING"], expected=None, valid=None, remaining=None)
    pieces, reasons, refs = [], [], []
    for sid, (family, axis) in zip(ids, RULES[n]):
        try:
            snap = coverage._row(cdb, binding, sid)
            if snap["family"] != family or snap["axis"] != axis or snap["status"] != "PUBLISHED":
                reasons.append("METRIC_CONTRACT_MISMATCH")
                continue
            desc, _ = describe(root, scope, binding, family, snap["selection"])
            source = cdb.execute("SELECT source FROM snapshots WHERE binding=? AND id=?", (binding, sid)).fetchone()[0]
            if desc["token"] != source:
                reasons.append("METRIC_STALE")
                continue
            st = snap["stats"]
            bound = policy["bounds"].get(gid(n), {})
            scoped = policy["scopeBindings"].get(gid(n), {})
            allowed = set(bound.get("acceptedBlockers", [])) if bound.get("snapshotIds") == ids else set()
            if scoped.get("snapshotIds") == ids:
                allowed.update(scoped.get("acceptedBlockers", []))
            blockers = {b for b in st["blockers"] if isinstance(b, str)} | (
                {"STRUCTURED_BLOCKER"} if any(not isinstance(b, str) for b in st["blockers"]) else set())
            if snap["state"] != "FIXED" or st["issues"] or blockers - allowed:
                reasons.append("DENOMINATOR_OR_SCOPE_UNRESOLVED")
            if st["denominator"] == 0:
                empty = policy["emptySets"].get(gid(n), {})
                if not empty.get("basis") or empty.get("snapshotId") != sid or not empty.get("evidenceRefs"):
                    reasons.append("EMPTY_SET_WITHOUT_EVIDENCE")
            if st["remaining"]:
                reasons.append("MISSING_OBLIGATIONS")
            pieces.append(dict(expected=st["denominator"], valid=st["numerator"], remaining=st["remaining"],
                               digest=st["expectedSetDigest"], snapshotId=sid))
            refs.append(sid)
        except (ValueError, KeyError):
            reasons.append("METRIC_UNAVAILABLE")
    status = "PASS" if not reasons else "STALE" if "METRIC_STALE" in reasons else \
             "FAIL" if "MISSING_OBLIGATIONS" in reasons else "UNKNOWN"
    if n in FINITE:
        # A finite result is valid only for the explicitly approved boundary.
        if gid(n) not in policy["bounds"]:
            status = "UNKNOWN"
            reasons.append("BOUNDARY_APPROVAL_REQUIRED")
        elif status == "PASS" and policy["bounds"][gid(n)].get("snapshotIds") != ids:
            status = "UNKNOWN"
            reasons.append("BOUNDARY_EVIDENCE_BINDING_REQUIRED")
        elif status == "PASS" and n != 22:
            ok, reason = exploration_bound(root, cdb, binding, ids[0], n, policy["bounds"][gid(n)])
            if not ok:
                status, reasons = "UNKNOWN", [reason]
    if n == 22 and status == "PASS":
        status, reasons = formal_quality(root, scope, cdb, binding, ids[0], policy["bounds"].get(gid(n), {}))
    return dict(status=status, reasons=sorted(set(reasons)), metrics=pieces, evidenceRefs=refs,
                expected=pieces[0]["expected"] if pieces else None, valid=pieces[0]["valid"] if pieces else None,
                remaining=pieces[0]["remaining"] if pieces else None)


def exploration_bound(root, cdb, binding, sid, n, bound):
    from coverage_sources import open_store
    snap = coverage._row(cdb, binding, sid)
    selection = snap["selection"]
    if n in (17, 18, 19):
        db = open_store(root, "combinations.sqlite3")
        try:
            row = db.execute("SELECT spec,status FROM runs WHERE binding=? AND id=?", (binding, selection.get("runId"))).fetchone()
            if not row or row[1] != "COMPLETE":
                return False, "COMBINATION_RUN_INCOMPLETE"
            spec = db.execute("SELECT body FROM specs WHERE binding=? AND digest=?", (binding, row[0])).fetchone()
            mode = json.loads(spec[0])["generationPolicy"]["mode"] if spec else None
            if mode != bound.get("mode"):
                return False, "COMBINATION_POLICY_MISMATCH"
            if n == 18 and mode != "EXHAUSTIVE" and not bound.get("limitedScope"):
                return False, "NON_EXHAUSTIVE_SCOPE_NOT_APPROVED"
            return True, None
        finally:
            db.close()
    if n in (20, 21):
        from sequence_workbench import GENERATOR
        db = open_store(root, "sequences.sqlite3")
        try:
            dg = selection.get("specDigest") or bound.get("specDigest")
            row = db.execute("SELECT body FROM specs WHERE binding=? AND digest=?", (binding, dg)).fetchone()
            run = selection.get("runId")
            if not row or digest([binding, dg, GENERATOR]) != run:
                return False, "SEQUENCE_MODEL_MISMATCH"
            policy = json.loads(row[0])["policy"]
            status = db.execute("SELECT cursor,total FROM runs WHERE binding=? AND id=?", (binding, run)).fetchone()
            if not status or status[1] is None or status[0] != status[1] or policy["mode"] != bound.get("mode"):
                return False, "SEQUENCE_FRONTIER_OR_POLICY_MISMATCH"
            if not bound.get("limitedScope") or not bound.get("clockDomain"):
                return False, "SEQUENCE_BOUNDARY_NOT_APPROVED"
            return True, None
        finally:
            db.close()
    return False, "BOUNDARY_SOURCE_UNAVAILABLE"


def formal_quality(root, scope, cdb, binding, sid, bound):
    from coverage_sources import open_store
    snap = coverage._row(cdb, binding, sid)
    model = snap["selection"].get("modelDigest")
    db = open_store(root, "formal.sqlite3")
    try:
        row = db.execute("SELECT body FROM models WHERE binding=? AND digest=?", (binding, model)).fetchone()
        if not row:
            return "UNKNOWN", ["FORMAL_MODEL_UNAVAILABLE"]
        spec = json.loads(row[0])
        results = dict(db.execute("SELECT ordinal,body FROM results WHERE binding=? AND model=?", (binding, model)))
        for i, o in enumerate(spec["obligations"]):
            result = json.loads(results[i]) if i in results else {}
            if result.get("result") not in ("SAT", "UNSAT") or result.get("replay") not in (None, "CONFIRMED"):
                return "UNKNOWN", ["FORMAL_UNDECIDED_OR_REPLAY_UNCONFIRMED"]
            if result.get("result") == "SAT" and result.get("replay") != "CONFIRMED":
                return "UNKNOWN", ["FORMAL_WITNESS_NOT_CONFIRMED"]
            if o.get("mode") == "BMC":
                if sid not in bound.get("snapshotIds", []) or type(bound.get("maxDepth")) is not int or o["bound"] > bound["maxDepth"]:
                    return "UNKNOWN", ["BMC_BOUND_NOT_APPROVED"]
                if result.get("result") == "SAT":
                    return "FAIL", ["BOUNDED_COUNTEREXAMPLE"]
            elif o["kind"] in ("GAP", "EFFECT_CONFLICT", "IMPLICATION", "EQUIVALENCE", "FORBIDDEN", "BOUNDARY", "OVERFLOW") \
                    and result.get("result") != "UNSAT":
                return "FAIL", ["FORMAL_VIOLATION_CANDIDATE"]
            elif o["kind"] == "VACUITY" and result.get("result") != "SAT":
                return "FAIL", ["VACUOUS_ANTECEDENT"]
        return "PASS", []
    finally:
        db.close()


def fingerprints(root, scope, artifacts):
    checks = []
    for kind, path, expected in (
        [("SOURCE", d.get("relativePath"), d.get("sha256")) for d in scope["documents"]] +
        [(a["kind"], a["path"], a["sha256"]) for a in artifacts]
    ):
        actual = None
        try:
            p = check_relative_path(root, path)
            if p.is_file():
                actual = file_digest(p)
        except (OSError, ValueError, TypeError):
            pass
        checks.append(dict(kind=kind, path=path, expected=expected, actual=actual,
                           matches=bool(expected and actual == expected)))
    return checks


def output_checks(root, scope):
    """Check committed structured results against the active plan's primary obligations."""
    from pass_workbench import plan_path
    from planner_workbench import readonly, workbench_page
    from run_workbench import key
    import ai_structured_output_store as storage
    schema_digest = digest([storage.schema_digest(),
        storage.schema_digest(storage.SCHEMA_PATH.with_name("ai-structured-stream-candidate.schema.json"))])
    path = plan_path(root)
    if not path.exists() or not workbench_page(root, scope["snapshotId"], scope["profileId"], limit=1).get("available"):
        return "UNKNOWN", ["PLAN_UNAVAILABLE"], None
    db = readonly(path)
    expected, valid = 0, 0
    proof = hashlib.sha256()
    try:
        meta = json.loads(db.execute("SELECT body FROM plan_meta WHERE id=1").fetchone()[0])
        if meta["scopeId"] != scope["coverageScopeId"] or meta["snapshotId"] != scope["snapshotId"] or \
                meta["profileId"] != scope["profileId"] or meta["generation"] != scope["generation"] or meta.get("provisional"):
            return "UNKNOWN", ["PLAN_SCOPE_OR_DENOMINATOR_UNRESOLVED"], None
        proof.update(meta["fingerprint"].encode())
        if db.execute("SELECT COUNT(*) FROM shards").fetchone()[0] != meta["shardCount"]:
            return "FAIL", ["PLAN_SHARDS_INCOMPLETE"], None
        from coverage_sources import open_store
        for dg, body in db.execute("SELECT digest,body FROM shards ORDER BY number"):
            shard = json.loads(body)
            if digest(shard) != dg:
                return "FAIL", ["EXPECTED_SET_TAMPERED"], None
            proof.update(dg.encode())
            tasks = [t for t in shard["plan"]["tasks"] if t["status"] != "SUPERSEDED"]
            expected += sum(len(t["primary"]) for t in tasks)
            try:
                ledger = open_store(root, "runs/" + dg + ".sqlite3")
            except ValueError:
                continue
            try:
                tables = {r[0] for r in ledger.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "structured_checks" not in tables:
                    continue
                checked = set()
                for a, raw, raw_digest, validator, r in ledger.execute(
                        "SELECT attempt,raw,digest,validator,result FROM structured_checks WHERE schema_digest=?", (schema_digest,)):
                    if storage.sha256(raw) == raw_digest and validator.startswith("ai_structured_output/1:" + storage.ADAPTER_VERSION + ":") \
                            and json.loads(r).get("headerValid"):
                        checked.add(a)
                        proof.update(digest([a, raw_digest, validator, r]).encode())
                results = {}
                for t, k, a, p, rd in ledger.execute("SELECT task_id,key,attempt_id,payload,digest FROM results ORDER BY task_id,key"):
                    proof.update(digest([t, k, a, rd]).encode())
                    results[(t, k)] = (a, json.loads(p))
                for task in tasks:
                    for entry in task["primary"]:
                        item = results.get((task["taskId"], key(entry)))
                        if item and item[0] in checked and item[1].get("inputDigest") == task["inputDigest"] and \
                                (item[1].get("outputRecord") or {}).get("disposition") not in (None, "PARTIAL"):
                            valid += 1
            finally:
                ledger.close()
        if expected != meta["expectedAssignments"]:
            return "FAIL", ["EXPECTED_ASSIGNMENTS_MISMATCH"], proof.hexdigest()
        return ("PASS", [], proof.hexdigest()) if expected and expected == valid else (
            "FAIL", ["STRUCTURED_OUTPUT_INCOMPLETE"], proof.hexdigest())
    finally:
        db.close()


def evaluate_current(root, scope, db, policy_id, policy):
    binding = scope_binding(scope)
    required = gate.stage_gates(policy["stage"])
    checks = fingerprints(root, scope, policy["artifacts"])
    source_ok = [c for c in checks if c["kind"] == "SOURCE"]
    artifact_ok = [c for c in checks if c["kind"] != "SOURCE"]
    observed = {}
    cdb = coverage.open_db(root)
    try:
        for g in sorted(required):
            n = number(g)
            if n == 30:
                continue
            if n == 1:
                ok = bool(source_ok) and bool(scope.get("inventoryDigest")) and not scope.get("denominatorIssues") and all(
                    d.get("registration") == "REGISTERED" and d.get("sha256") for d in scope["documents"])
                status, reasons = ("PASS", []) if ok else ("UNKNOWN", ["INVENTORY_INCOMPLETE"])
            elif n == 2:
                ok = bool(source_ok) and all(c["matches"] for c in source_ok)
                status, reasons = ("PASS", []) if ok else ("FAIL", ["SOURCE_HASH_MISMATCH"])
            elif n == 4:
                result = metric_gate(root, scope, cdb, binding, n, policy["metrics"].get(g, []), policy)
                if result["status"] == "PASS" and not scope.get("decompositionDigest"):
                    result.update(status="UNKNOWN", reasons=["DECOMPOSITION_EVIDENCE_REQUIRED"])
                observed[g] = result
                continue
            elif n == 5:
                missing = []
                for required_gate in required:
                    j = number(required_gate)
                    if j in RULES:
                        ids = policy["metrics"].get(required_gate, [])
                        if len(ids) != len(RULES[j]):
                            missing.append(required_gate)
                            continue
                        for sid in ids:
                            try:
                                s = coverage._row(cdb, binding, sid)
                                if s["state"] != "FIXED" or s["status"] != "PUBLISHED":
                                    missing.append(required_gate)
                            except ValueError:
                                missing.append(required_gate)
                status, reasons = ("UNKNOWN", ["EXPECTED_SETS_UNRESOLVED", *sorted(set(missing))]) if missing else ("PASS", [])
            elif n == 8:
                status, reasons, proof = output_checks(root, scope)
            elif n == 29:
                from change_workbench import completion_blockers
                changes = completion_blockers(root, scope)
                kinds = {a["kind"] for a in artifact_ok}
                need = set()
                stage = gate.STAGES.index(policy["stage"])
                if stage >= 4: need.add("RTL")
                if stage >= 5: need.update(("TEST", "CHECKER"))
                if stage >= 6: need.add("RUN")
                if any(c["pending"] or not c["sourceMatches"] for c in changes):
                    status, reasons = "UNKNOWN", ["CHANGE_IMPACT_REVIEW_PENDING"]
                elif any(not c["matches"] for c in checks):
                    status, reasons = "FAIL", ["EVIDENCE_INCONSISTENT"]
                elif need - kinds:
                    status, reasons = "UNKNOWN", ["ARTIFACT_INVENTORY_INCOMPLETE"]
                else:
                    status, reasons = "PASS", []
            elif n in RULES:
                observed[g] = metric_gate(root, scope, cdb, binding, n, policy["metrics"].get(g, []), policy)
                continue
            else:
                status, reasons = "UNKNOWN", ["NO_PREDICATE"]
            observed[g] = dict(status=status, reasons=reasons, expected=None, valid=None, remaining=None,
                               evidenceRefs=([proof] if n == 8 and proof else
                                             [digest(changes)] if n == 29 and changes else []))
    finally:
        cdb.close()
    input_digest = digest([VERSION, binding, scope.get("storeVersion"), policy_id, checks, observed])
    exceptions = {}
    for eid, body, reviewer in db.execute("SELECT id,body,reviewer FROM exceptions WHERE binding=? AND policy=? AND input=?",
                                         (binding, policy_id, input_digest)):
        e = json.loads(body)
        if reviewer and e["expires"] > time.time() and e["gateId"] in policy["exceptionGates"]:
            exceptions.setdefault(e["gateId"], []).append(eid)
    deps = gate.gate_deps({})
    deps["GATE-029"] = sorted(required - {"GATE-029", "GATE-030"})
    deps["GATE-030"] = sorted(required - {"GATE-030"})
    results = {}
    for g in gate.topological_order(deps, required):
        n = number(g)
        own = observed.get(g, dict(status="NOT_EVALUATED", reasons=["FINAL_APPROVAL_REQUIRED"], evidenceRefs=[]))
        status, reasons = own["status"], list(own["reasons"])
        waiver_refs = []
        if n not in HARD and status in ("FAIL", "UNKNOWN") and g in exceptions:
            status, waiver_refs = "WAIVED", exceptions[g]
        unmet = [d for d in deps.get(g, []) if d in results and results[d]["status"] not in gate.SATISFIED]
        if unmet:
            if status in ("PASS", "WAIVED", "NOT_APPLICABLE") or n == 30:
                status = "BLOCKED"
                waiver_refs = []
            reasons.append("DEPENDENCY_NOT_SATISFIED:" + ",".join(unmet))
        dependency_waivers = gate.dependency_waivers({d: results[d] for d in deps.get(g, []) if d in results})
        status = gate.conditional_status(status, dependency_waivers)
        remaining = []
        if status not in gate.SATISFIED and n != 30:
            remaining = [dict(reason=r, snapshotIds=own.get("evidenceRefs", [])) for r in reasons]
        results[g] = dict(own, status=status, reasons=reasons, gateId=g, title=gate.GATE_TITLES[n],
                          snapshotDigest=input_digest, gateRevision=1, evaluatorVersion=VERSION,
                          dependencyEvaluationRefs=unmet, hard=n in HARD and status in ("FAIL", "UNKNOWN", "STALE"),
                          waiverRefs=waiver_refs, dependencyWaiverRefs=dependency_waivers, remainingItems=remaining)
    overall = gate.overall_status(results)
    return dict(targetStage=policy["stage"], policyRevision=policy["revision"], snapshotDigest=input_digest,
                overall=overall, gates=results, artifacts=checks, evaluatorVersion=VERSION)


def human(actor):
    return isinstance(actor, str) and bool(actor.strip()) and actor.lower() != "ai" and not actor.lower().startswith("ai:")


def load_policy(db, binding, pid, approved=True):
    row = db.execute("SELECT body,author FROM policies WHERE binding=? AND id=?", (binding, pid)).fetchone()
    if not row or digest(json.loads(row[0])) != pid:
        raise ValueError("policy unavailable or changed")
    if approved and not db.execute("SELECT 1 FROM policy_reviews WHERE binding=? AND id=?", (binding, pid)).fetchone():
        raise ValueError("policy approval required")
    return json.loads(row[0]), row[1]


def load_evaluation(db, binding, eid):
    row = db.execute("SELECT policy,body FROM evaluations WHERE binding=? AND id=?", (binding, eid)).fetchone()
    if not row or digest([row[0], json.loads(row[1])]) != eid:
        raise ValueError("evaluation unavailable or changed")
    return row[0], json.loads(row[1])


def action(root, scope, operation, actor, reason, payload):
    binding = scope_binding(scope)
    db = db_open(root)
    try:
        if operation == "completion-catalog":
            return dict(stages=gate.STAGES, gates=[dict(id=g, title=gate.GATE_TITLES[number(g)]) for g in gate.GATE_IDS],
                        rules={gid(n): rules for n, rules in RULES.items()}, hard=[gid(n) for n in sorted(HARD)])
        if operation in ("completion-policy-preview", "completion-policy-save"):
            if not human(actor) or not reason:
                raise ValueError("human author and reason required")
            data = payload.get("policy") if operation.endswith("save") else payload
            body = policy_body(root, scope, data)
            pid = digest(body)
            token = digest([binding, pid, actor, reason])
            if operation.endswith("preview"):
                return dict(policyId=pid, previewDigest=token, required=sorted(gate.stage_gates(body["stage"])), policy=body)
            if payload.get("previewDigest") != token:
                raise ValueError("policy preview changed")
            db.execute("INSERT OR IGNORE INTO policies VALUES (?,?,?,?)", (binding, pid, json.dumps(body), actor))
            return dict(policyId=pid)
        if operation in ("completion-policy-review-preview", "completion-policy-review"):
            pid = payload.get("policyId")
            policy, author = load_policy(db, binding, pid, approved=False)
            if not human(actor) or actor == author or not reason:
                raise ValueError("independent policy reviewer required")
            token = digest([binding, pid, actor, reason, "POLICY_APPROVE"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, policy=policy)
            if payload.get("previewDigest") != token:
                raise ValueError("policy review preview changed")
            db.execute("INSERT OR IGNORE INTO policy_reviews VALUES (?,?,?,?)", (binding, pid, actor, reason))
            return dict(approved=True)
        if operation == "completion-evaluate":
            pid = payload.get("policyId")
            policy, _ = load_policy(db, binding, pid)
            report = evaluate_current(root, scope, db, pid, policy)
            eid = digest([pid, report])
            db.execute("INSERT OR IGNORE INTO evaluations VALUES (?,?,?,?,?,?)",
                       (binding, eid, pid, json.dumps(report), None, time.time()))
            return dict(evaluationId=eid, report=report)
        if operation == "completion-history":
            return dict(evaluations=[dict(id=i, policyId=p, created=t) for i, p, t in db.execute(
                "SELECT id,policy,created FROM evaluations WHERE binding=? ORDER BY created DESC LIMIT 100", (binding,))])
        if operation in ("completion-current", "completion-approve-preview", "completion-approve"):
            eid = payload.get("evaluationId")
            pid, old = load_evaluation(db, binding, eid)
            policy, author = load_policy(db, binding, pid)
            current = evaluate_current(root, scope, db, pid, policy)
            if digest([pid, current]) != eid:
                if operation == "completion-current":
                    return dict(evaluationId=eid, status="STALE", historical=old, current=current)
                raise ValueError("completion snapshot changed; evaluate again")
            manifest_row = db.execute("SELECT body FROM manifests WHERE binding=? AND evaluation=?", (binding, eid)).fetchone()
            if operation == "completion-current":
                manifest = json.loads(manifest_row[0]) if manifest_row else None
                return dict(evaluationId=eid, report=old, manifest=manifest, status=manifest["overall"] if manifest else old["overall"])
            reviewer = db.execute("SELECT reviewer FROM policy_reviews WHERE binding=? AND id=?", (binding, pid)).fetchone()[0]
            if not human(actor) or actor == author or not reason:
                raise ValueError("independent final approver required")
            if old["overall"] != "READY_FOR_APPROVAL":
                raise ValueError("required gates are not satisfied")
            token = digest([binding, eid, actor, reason, "FINAL_APPROVE"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, snapshotDigest=old["snapshotDigest"], overall=old["overall"])
            if payload.get("previewDigest") != token:
                raise ValueError("final approval preview changed")
            approved = json.loads(json.dumps(old))
            final = approved["gates"]["GATE-030"]
            final.update(status=gate.conditional_status("PASS", final.get("dependencyWaiverRefs", [])),
                         reasons=[], evidenceRefs=[eid])
            approved["overall"] = gate.overall_status(approved["gates"])
            approval = dict(approver=dict(kind="human", id=actor), reason=reason, snapshotDigest=old["snapshotDigest"])
            manifest = gate.build_manifest(approved, artifacts={str(c["path"]): c["actual"] for c in old["artifacts"]},
                                           search_bounds=policy["bounds"], approval=approval)
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("INSERT OR IGNORE INTO approvals VALUES (?,?,?,?,?)", (binding, eid, actor, reason, time.time()))
                db.execute("INSERT OR IGNORE INTO manifests VALUES (?,?,?)", (binding, eid, json.dumps(manifest)))
                db.commit()
            except BaseException:
                db.rollback()
                raise
            return dict(evaluationId=eid, overall=approved["overall"], manifest=manifest)
        if operation in ("completion-exception-preview", "completion-exception-save"):
            if not human(actor) or not reason:
                raise ValueError("human exception author required")
            pid, report = load_evaluation(db, binding, payload.get("evaluationId"))
            policy, _ = load_policy(db, binding, pid)
            current = evaluate_current(root, scope, db, pid, policy)
            if digest([pid, current]) != payload["evaluationId"]:
                raise ValueError("evaluation stale")
            item = payload.get("exception") or {}
            g = item.get("gateId")
            if g not in policy["exceptionGates"] or number(g) in HARD or report["gates"][g]["status"] not in ("FAIL", "UNKNOWN"):
                raise ValueError("gate cannot be waived")
            if not all(item.get(k) for k in ("reason", "impact", "risk", "owner", "expires")) or \
                    type(item["expires"]) not in (int, float) or item["expires"] <= time.time():
                raise ValueError("exception basis and future expiry required")
            ev = bound_evidence(root, scope, item.get("evidence", []))
            if not ev:
                raise ValueError("exception evidence required")
            body = dict(gateId=g, reason=item["reason"], impact=item["impact"], risk=item["risk"],
                        owner=item["owner"], expires=item["expires"], evidenceRefs=sorted(ev))
            eid = digest([binding, pid, report["snapshotDigest"], body, actor])
            token = digest([eid, actor, reason])
            if operation.endswith("preview"):
                return dict(exceptionId=eid, previewDigest=token, exception=body)
            if payload.get("previewDigest") != token:
                raise ValueError("exception preview changed")
            db.execute("INSERT OR IGNORE INTO exceptions VALUES (?,?,?,?,?,?,?,?)",
                (binding, eid, pid, report["snapshotDigest"], json.dumps(body), actor, None, None))
            return dict(exceptionId=eid)
        if operation in ("completion-exception-review-preview", "completion-exception-review"):
            eid = payload.get("exceptionId")
            row = db.execute("SELECT policy,input,body,author FROM exceptions WHERE binding=? AND id=?", (binding, eid)).fetchone()
            if not row or not human(actor) or actor == row[3] or not reason:
                raise ValueError("independent exception reviewer required")
            policy, _ = load_policy(db, binding, row[0])
            current = evaluate_current(root, scope, db, row[0], policy)
            if current["snapshotDigest"] != row[1] or json.loads(row[2])["expires"] <= time.time():
                raise ValueError("exception stale or expired")
            token = digest([binding, eid, actor, reason, "EXCEPTION_APPROVE"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, exception=json.loads(row[2]))
            if payload.get("previewDigest") != token:
                raise ValueError("exception review preview changed")
            db.execute("UPDATE exceptions SET reviewer=?,reviewReason=? WHERE binding=? AND id=?", (actor, reason, binding, eid))
            return dict(approved=True)
        raise ValueError("unknown completion operation")
    finally:
        db.close()
