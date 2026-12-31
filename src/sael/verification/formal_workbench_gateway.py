"""Local UI gateway for source-bound formal models. Read paths never create ledgers."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

import formal_workbench as workbench
from formal_solver import digest
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path
from .formal_check_coverage import model_coverage
from . import formal_result_review
from sael.analysis.formal_control import formal_run_scope, request_formal_cancel, FormalCanceled


OPERATIONS = {"formal-evidence-preview", "formal-preview", "formal-save", "formal-approve-preview",
              "formal-approve", "formal-run", "formal-page", "formal-detail", "formal-retry", "formal-diagnose",
              "formal-assumption-audit", "formal-sensitivity", "formal-cancel",
              "formal-result-review-preview", "formal-result-review"}


def _ledger(root):
    name = ".sael/coverage/formal.sqlite3"
    path = check_relative_path(root, name)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, name + suffix)
    if not path.exists():
        return None
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def _model(db, scope, model_digest):
    if not isinstance(model_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", model_digest):
        raise ValueError("Invalid model digest")
    binding = scope_binding(scope)
    row = db.execute("SELECT body,author,reason FROM models WHERE binding=? AND digest=?",
                     (binding, model_digest)).fetchone()
    if not row:
        raise ValueError("Formal model unavailable or stale")
    spec = json.loads(row[0])
    if digest(spec) != model_digest:
        raise ValueError("Formal model digest mismatch")
    approval = db.execute("SELECT reviewer,reason FROM approvals WHERE binding=? AND digest=?",
                          (binding, model_digest)).fetchone()
    rows = db.execute("SELECT ordinal,json_extract(body,'$.result') FROM results WHERE binding=? AND model=?",
                      (binding, model_digest)).fetchall()
    coverage = model_coverage(spec["obligations"], rows, approval is not None)
    reviews = formal_result_review.coverage(db, binding, model_digest, len(spec["obligations"]))
    coverage.update(resultReviews=reviews, approvedRate=reviews["approvedRate"],
                    resultApproval="REVIEWED" if reviews["reviewed"] else "NOT_REVIEWED")
    statuses = coverage["statuses"]
    count = coverage["recorded"]
    decided = coverage["decided"]
    return spec, dict(modelDigest=model_digest, author=row[1], reason=row[2],
                      engineStale=spec.get("generator") != workbench.VERSION
                          or spec.get("solverVersion") != workbench.solver_version(),
                      approval=dict(reviewer=approval[0], reason=approval[1]) if approval else None,
                      approximation=spec["approximation"], total=len(spec["obligations"]), completed=count,
                      coverage=coverage,
                      progress=dict(decided=decided, remaining=len(spec["obligations"])-decided, statuses=statuses))


def dispatch(root, snapshot, profile, operation, payload=None, actor="", reason=""):
    """Dispatch only named operations against the current registered source scope."""
    from readonly_scope_cache import current_scope
    payload = {} if payload is None else payload
    if not isinstance(payload, dict):
        raise ValueError("Invalid formal payload")
    if operation == "scopes":
        if payload:
            raise ValueError("Unexpected scope parameters")
        try:
            scopes, _ = current_scope(root, snapshot, profile, None)
        except KeyError:
            scopes = []
        return dict(scopes=scopes)
    scope_id = payload.get("scopeId")
    if not isinstance(scope_id, str) or not scope_id:
        raise ValueError("Source scope required")
    _, scope = current_scope(root, snapshot, profile, scope_id)
    if scope is None or (scope.get("snapshotId"), scope.get("profileId")) != (snapshot, profile):
        raise ValueError("Source scope unavailable")
    args = {k: v for k, v in payload.items() if k != "scopeId"}
    if operation == "locate":
        if set(args) != {"modelDigest", "obligationId"} or not isinstance(args["obligationId"], str):
            raise ValueError("Invalid formal location")
        db = _ledger(root)
        if db is None:
            raise ValueError("Formal ledger unavailable")
        with closing(db):
            spec, info = _model(db, scope, args["modelDigest"])
            index = next((i for i, o in enumerate(spec["obligations"]) if o["id"] == args["obligationId"]), None)
            if index is None:
                raise ValueError("Formal obligation unavailable")
            return dict(model=info, index=index)
    if operation == "execution-history":
        if set(args) - {"modelDigest", "offset"} or "modelDigest" not in args:
            raise ValueError("Invalid execution history parameters")
        db = _ledger(root)
        if db is None:
            raise ValueError("Formal ledger unavailable")
        with closing(db):
            _model(db, scope, args["modelDigest"])
            from . import formal_run_history
            return formal_run_history.page(db, scope_binding(scope), args["modelDigest"], args.get("offset", 0))
    if operation in ("models", "obligations", "inspect", "translation", "run-preview", "sensitivity-preview", "evidence-bundle",
                     "assumption-audit-preview", "retry-preview", "attempts"):
        db = _ledger(root)
        if db is None:
            if operation == "models":
                return dict(items=[], next=None)
            raise ValueError("Formal ledger unavailable")
        with closing(db):
            if operation == "models":
                offset = args.get("offset", 0)
                if set(args) - {"offset"} or type(offset) is not int or not 0 <= offset <= 10**9:
                    raise ValueError("Invalid model page")
                rows = db.execute("""SELECT m.digest,m.author,m.reason,json_extract(m.body,'$.approximation'),
                    json_array_length(m.body,'$.obligations'),a.reviewer,a.reason,
                    (SELECT COUNT(*) FROM results r WHERE r.binding=m.binding AND r.model=m.digest)
                    FROM models m LEFT JOIN approvals a ON a.binding=m.binding AND a.digest=m.digest
                    WHERE m.binding=? ORDER BY m.digest LIMIT 51 OFFSET ?""", (scope_binding(scope), offset)).fetchall()
                return dict(items=[dict(modelDigest=r[0], author=r[1], reason=r[2], approximation=r[3], total=r[4],
                                        approval=dict(reviewer=r[5], reason=r[6]) if r[5] else None, completed=r[7])
                                   for r in rows[:50]],
                            next=offset+50 if len(rows)>50 else None)
            if operation == "translation":
                if set(args) - {"modelDigest", "offset"}:
                    raise ValueError("Invalid translation page")
                spec, _ = _model(db, scope, args.get("modelDigest"))
                from formal_translation_audit import audit, summary
                result = audit(spec)
                offset = args.get("offset", 0)
                if type(offset) is not int or not 0 <= offset <= len(result["items"]):
                    raise ValueError("Invalid translation offset")
                return dict(audit=summary(spec), items=result["items"][offset:offset+50],
                            next=offset+50 if offset+50 < len(result["items"]) else None)
            if operation == "run-preview":
                if set(args) != {"modelDigest"}:
                    raise ValueError("Invalid run preview parameters")
                dg = args["modelDigest"]
                spec, info = _model(db, scope, dg)
                if not info["approval"] or info["completed"] >= info["total"]:
                    raise ValueError("Approved pending obligation required")
                index = info["completed"]
                return dict(index=index, obligation=spec["obligations"][index],
                            assumptions=workbench.obligation_assumptions(spec, spec["obligations"][index]),
                            approximation=spec["approximation"], timeoutMs=spec.get("timeoutMs", 1000),
                            resourceLimit=spec.get("resourceLimit"),
                            previewDigest=digest([scope_binding(scope), dg, index, "RUN"]))
            if operation == "assumption-audit-preview":
                if set(args) not in ({"modelDigest"}, {"modelDigest", "index"}):
                    raise ValueError("Invalid assumption audit preview parameters")
                dg = args["modelDigest"]
                spec, _ = _model(db, scope, dg)
                return workbench.audit_plan(spec, scope_binding(scope), dg, args.get("index"))
            if operation in ("retry-preview", "attempts"):
                allowed = {"modelDigest", "index"} | ({"offset"} if operation == "attempts" else set())
                if set(args) - allowed or not {"modelDigest", "index"} <= set(args):
                    raise ValueError("Invalid attempt parameters")
                dg, index = args["modelDigest"], args["index"]
                spec, info = _model(db, scope, dg)
                if type(index) is not int or not 0 <= index < info["total"]:
                    raise ValueError("Invalid obligation index")
                if operation == "retry-preview":
                    if not info["approval"]:
                        raise ValueError("Approved model required")
                    row = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?",
                                     (scope_binding(scope), dg, index)).fetchone()
                    attempt = db.execute("SELECT COUNT(*) FROM attempts WHERE binding=? AND model=? AND ordinal=?",
                                         (scope_binding(scope), dg, index)).fetchone()[0]
                    return workbench.retry_plan(spec, scope_binding(scope), dg, index, json.loads(row[0]) if row else None, attempt)
                offset = args.get("offset", 0)
                if type(offset) is not int or not 0 <= offset <= 10**9:
                    raise ValueError("Invalid attempt offset")
                rows = db.execute("SELECT attempt,body FROM attempts WHERE binding=? AND model=? AND ordinal=? "
                                  "AND attempt>=? ORDER BY attempt LIMIT 21",
                                  (scope_binding(scope), dg, index, offset)).fetchall()
                return dict(items=[dict(attempt=n, result=json.loads(body)) for n, body in rows[:20]],
                            next=rows[20][0] if len(rows)>20 else None)
            if operation == "sensitivity-preview":
                if set(args) != {"modelDigest", "index", "assumptionId"}:
                    raise ValueError("Invalid sensitivity preview parameters")
                dg = args["modelDigest"]
                spec, info = _model(db, scope, dg)
                if not info["approval"]:
                    raise ValueError("Approved model required")
                plan = workbench.sensitivity_plan(spec, scope_binding(scope), dg, args["index"], args["assumptionId"])
                row = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?",
                                 (scope_binding(scope), dg, args["index"])).fetchone()
                if not row:
                    raise ValueError("Original result required")
                return dict(plan, original=json.loads(row[0]), approximation=spec["approximation"],
                            timeoutMs=spec.get("timeoutMs", 1000))
            if operation == "obligations":
                if set(args) - {"modelDigest", "offset"}:
                    raise ValueError("Invalid obligation page")
                spec, info = _model(db, scope, args.get("modelDigest"))
                offset = args.get("offset", 0)
                if type(offset) is not int or not 0 <= offset <= info["total"]:
                    raise ValueError("Invalid obligation offset")
                found = dict(db.execute("SELECT ordinal,body FROM results WHERE binding=? AND model=? "
                                        "AND ordinal>=? AND ordinal<?", (scope_binding(scope), args["modelDigest"], offset, offset+50)))
                items = []
                for i, o in enumerate(spec["obligations"][offset:offset+50], offset):
                    r = json.loads(found[i]) if i in found else {}
                    items.append(dict(index=i, id=o["id"], kind=o["kind"], mode=o.get("mode", "STATIC"),
                                      bound=o.get("bound"), result=r.get("result", "NOT_RUN")))
                return dict(model=info, items=items, next=offset+50 if offset+50 < info["total"] else None)
            if set(args) != {"modelDigest", "index"}:
                raise ValueError("Invalid inspection parameters")
            spec, info = _model(db, scope, args["modelDigest"])
            index = args["index"]
            if type(index) is not int or not 0 <= index < info["total"]:
                raise ValueError("Invalid obligation index")
            obligation = spec["obligations"][index]
            result = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?",
                                (scope_binding(scope), args["modelDigest"], index)).fetchone()
            review = formal_result_review.latest(db, scope_binding(scope), args["modelDigest"], index)
            if review and (not result or review["resultDigest"] != digest(json.loads(result[0]))):
                review = None  # A retried result needs a fresh review.
            if operation == "evidence-bundle":
                if result is None:
                    raise ValueError("Recorded formal result required")
                refs = set(obligation["evidenceRefs"])
                for assumption in workbench.obligation_assumptions(spec, obligation):
                    refs.update(assumption["evidenceRefs"])
                bundle = dict(schema="sael.formal-evidence.v1", snapshotId=snapshot, profileId=profile,
                              scopeId=scope_id, modelDigest=args["modelDigest"], modelApproval=info["approval"],
                              approximation=spec["approximation"], timeoutMs=spec.get("timeoutMs", 1000),
                              obligation=obligation, assumptions=workbench.obligation_assumptions(spec, obligation), types=spec["types"],
                              evidence={k: spec["evidence"][k] for k in sorted(refs)}, result=json.loads(result[0]),
                              resultApproval=review or "NOT_REVIEWED", rtlProof="NOT_ESTABLISHED")
                return dict(bundle=bundle, bundleDigest=digest(bundle))
            diagnostic = db.execute("SELECT body FROM diagnostics WHERE binding=? AND model=? AND ordinal=?",
                                    (scope_binding(scope), args["modelDigest"], index)).fetchone()
            audit = None
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assumption_audits'").fetchone():
                row = db.execute("SELECT body FROM assumption_audits WHERE binding=? AND model=? "
                                 "AND (json_extract(body,'$.index')=? OR json_extract(body,'$.index') IS NULL) "
                                 "ORDER BY (json_extract(body,'$.index')=?) DESC,rowid DESC LIMIT 1",
                                 (scope_binding(scope), args["modelDigest"], index, index)).fetchone()
                audit = json.loads(row[0]) if row else None
            scoped_assumptions = workbench.obligation_assumptions(spec, obligation)
            if audit and set(audit.get("assumptionIds", [])) != {a["id"] for a in scoped_assumptions}:
                audit = None  # A global audit does not establish this subset's consistency.
            return dict(model=info, index=index, obligation=obligation, types=spec["types"],
                        approximation=spec["approximation"], timeoutMs=spec.get("timeoutMs", 1000),
                        resourceLimit=spec.get("resourceLimit"), assumptions=scoped_assumptions, evidence=spec["evidence"],
                        result=json.loads(result[0]) if result else None, resultReview=review,
                        diagnostics=json.loads(diagnostic[0]) if diagnostic else None, assumptionAudit=audit)
    if operation not in OPERATIONS:
        raise ValueError("Unknown formal operation")
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 128 or not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("Actor and reason required")
    if operation in ("formal-assumption-audit", "formal-retry") and not isinstance(args.get("previewDigest"), str):
        raise ValueError("Formal operation preview required")
    if operation == "formal-cancel":
        if set(args) != {"modelDigest"}:
            raise ValueError("Invalid cancellation parameters")
        dg = args["modelDigest"]
        if not isinstance(dg, str) or not re.fullmatch(r"[0-9a-f]{64}", dg):
            raise ValueError("Invalid model digest")
        return dict(cancelRequested=request_formal_cancel((str(Path(root).resolve()), scope_binding(scope), dg)))
    # Running a single obligation keeps interactive requests bounded. The ledger resumes by ordinal.
    if operation == "formal-run":
        dg = args.get("modelDigest")
        if not isinstance(dg, str) or not re.fullmatch(r"[0-9a-f]{64}", dg):
            raise ValueError("Invalid model digest")
        from . import formal_run_history
        binding = scope_binding(scope)
        if set(args) != {"modelDigest", "previewDigest"}:
            raise ValueError("Formal run preview required")
        db = _ledger(root)
        if db is None:
            raise ValueError("Formal ledger unavailable")
        with closing(db):
            _, info = _model(db, scope, dg)
            if (not info["approval"] or info["engineStale"] or info["completed"] >= info["total"]
                    or args["previewDigest"] != digest([binding, dg, info["completed"], "RUN"])):
                raise ValueError("Formal run preview changed")
        run = formal_run_history.start(root, binding, dg, actor.strip(), reason.strip(), args.get("previewDigest"))
        try:
            with formal_run_scope((str(Path(root).resolve()), scope_binding(scope), dg)):
                result = workbench.action(root, scope, operation, actor.strip(), reason.strip(), dict(args, size=1))
        except FormalCanceled:
            formal_run_history.finish(root, binding, dg, run, "CANCELED")
            return dict(result="CANCELED", runId=run)
        except Exception:
            formal_run_history.finish(root, binding, dg, run, "ERROR")
            raise
        formal_run_history.finish(root, binding, dg, run, "COMPLETED")
        return dict(result, runId=run)

    return workbench.action(root, scope, operation, actor.strip(), reason.strip(), args)
