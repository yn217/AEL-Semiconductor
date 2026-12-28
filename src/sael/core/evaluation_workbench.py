"""SEC-029 offline, revision-bound extraction evaluation. No model calls."""
import json
import math
import sqlite3
import statistics
import time
from collections import Counter, defaultdict

from ai_task_planner import canonical, digest
from security_confidentiality import check_relative_path

VERSION = "EVAL-1"
NAMES = (
    "Requirement Recall", "Requirement Precision", "F1", "Condition Recall", "Condition Accuracy",
    "Action Recall", "Action Accuracy", "Exception Recall", "Priority Accuracy", "Negation Accuracy",
    "Timing Accuracy", "Boundary Recall", "Numeric Accuracy", "Type Accuracy", "State Recall",
    "Transition Recall", "Interaction Recall", "Reference Recall", "Reference Accuracy", "Evidence Accuracy",
    "Table Accuracy", "Diagram Accuracy", "Unsupported Inference Rate", "False Negative Decision Rate",
    "Duplicate Rate", "Atomicity Accuracy", "Gap Detection Recall", "Conflict Detection Recall",
    "Mutation Detection Rate", "Structural Completion Rate")
FEATURES = {4: ("condition", "recall"), 5: ("condition", "accuracy"), 6: ("action", "recall"),
    7: ("action", "accuracy"), 8: ("exception", "recall"), 9: ("priority", "accuracy"),
    10: ("negation", "accuracy"), 11: ("timing", "accuracy"), 12: ("boundary", "recall"),
    13: ("numeric", "accuracy"), 14: ("type", "accuracy"), 15: ("state", "recall"),
    16: ("transition", "recall"), 17: ("interaction", "recall"), 18: ("reference", "recall"),
    19: ("reference", "accuracy"), 20: ("evidence", "accuracy"), 21: ("table", "accuracy"),
    22: ("diagram", "accuracy"), 26: ("atomicity", "accuracy"), 27: ("gap", "recall"),
    28: ("conflict", "recall"), 29: ("mutation", "recall")}
SPECIAL = {23: "unsupported", 24: "falseNegativeDecision", 25: "duplicate", 30: "structural"}
CONFIGS = ("A", "B", "C", "D", "E", "F")


def mid(n):
    return f"EVAL-{n:03d}"


def ratio(num, den, unknown=0, reason=None):
    return dict(numerator=num, denominator=den, value=num/den if den else None,
                unresolvedCount=unknown, lower=num/den if den else None,
                upper=min(1, (num+unknown)/den) if den else None,
                state="UNKNOWN" if reason == "EVIDENCE_SET_UNAVAILABLE" else
                "UNRESOLVED" if unknown else "VALIDATED" if den else "NOT_APPLICABLE", reason=reason)


def index(rows, label):
    if not isinstance(rows, list):
        raise ValueError(label + " must be a list")
    out = {}
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"] or r["id"] in out:
            raise ValueError("duplicate or missing " + label + " ID")
        out[r["id"]] = r
    return out


def dataset_body(root, data):
    if not isinstance(data, dict) or not data.get("revision") or data.get("partition") not in ("DEV", "TUNE", "HOLDOUT"):
        raise ValueError("dataset revision and partition required")
    docs = data.get("documents") or []
    if not docs:
        raise ValueError("source documents required")
    authorize_dataset(root, data)
    doc_ids = set()
    import hashlib
    for d in docs:
        if not d.get("id") or not d.get("seriesId") or d["id"] in doc_ids:
            raise ValueError("unique document and series IDs required")
        doc_ids.add(d["id"])
        path = check_relative_path(root, d.get("path"))
        h = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1024*1024), b""):
                h.update(block)
        if h.hexdigest() != d.get("sha256"):
            raise ValueError("dataset source hash mismatch")
    atoms = index(data.get("atoms"), "gold")
    for a in atoms.values():
        if a.get("documentId") not in doc_ids or not a.get("evidence") or not isinstance(a.get("features"), dict):
            raise ValueError("gold atom evidence and features required")
    obligations = data.get("obligations") or {}
    for name, rows in obligations.items():
        index(rows, name)
    return dict(revision=data["revision"], partition=data["partition"], documents=docs,
                atoms=list(atoms.values()), obligations=obligations, version=VERSION)


def score(gold, run, alignment):
    """Full matching is independently adjudicated. IDs are atomic units, not string similarity."""
    gs = index(gold["atoms"], "gold")
    ps = index(run["predictions"], "prediction")
    matched_g, matched_p, unknown_g, unknown_p = set(), set(), set(), set()
    fields = defaultdict(dict)
    used_g, used_p = set(), set()
    judgments = alignment.get("judgments", {})
    for group in alignment.get("groups", []):
        ga, pa = set(group.get("goldIds", [])), set(group.get("predictionIds", []))
        verdict = group.get("verdict")
        if not ga or not pa or any(g not in gs for g in ga) or any(p not in ps for p in pa) or \
                verdict not in ("FULL", "PARTIAL", "NO", "UNKNOWN"):
            raise ValueError("invalid alignment group")
        if used_g & ga or used_p & pa:
            raise ValueError("overlapping alignment groups")
        if not group.get("evidence"):
            raise ValueError("alignment evidence required")
        fv = group.get("fieldVerdicts", {})
        if (not isinstance(fv, dict) or any(v not in ("CORRECT", "INCORRECT", "UNKNOWN") for v in fv.values())
                or verdict == "FULL" and any(v != "CORRECT" for v in fv.values())
                or verdict == "NO" and any(v == "CORRECT" for v in fv.values())):
            raise ValueError("inconsistent field verdicts")
        used_g.update(ga); used_p.update(pa)
        if verdict == "FULL":
            matched_g.update(ga); matched_p.update(pa)
        elif verdict == "UNKNOWN":
            unknown_g.update(ga); unknown_p.update(pa)
        for g in ga:
            fields[g] = group.get("fieldVerdicts", {})
    confirmed_g = set(alignment.get("unmatchedGold", []))
    confirmed_p = set(alignment.get("unmatchedPredictions", []))
    if any(g not in gs for g in confirmed_g) or any(p not in ps for p in confirmed_p) or \
            confirmed_g & used_g or confirmed_p & used_p:
        raise ValueError("invalid unmatched adjudication")
    unknown_g.update(set(gs)-used_g-confirmed_g)
    unknown_p.update(set(ps)-used_p-confirmed_p)
    # Duplicate output claims never increase matched precision.
    signatures = {}
    duplicates = set()
    for pid, p in ps.items():
        sig = digest([p.get("features"), p.get("evidence")])
        if sig in signatures:
            duplicates.add(pid)
        else:
            signatures[sig] = pid
    matched_p -= duplicates
    unknown_p -= duplicates
    metrics = {}
    metrics[mid(1)] = ratio(len(matched_g), len(gs), len(unknown_g))
    metrics[mid(2)] = ratio(len(matched_p), len(ps), len(unknown_p))
    r, p = metrics[mid(1)]["value"], metrics[mid(2)]["value"]
    metrics[mid(3)] = dict(value=2*r*p/(r+p) if r is not None and p is not None and r+p else
                          0 if r == 0 and p == 0 else None, state="UNRESOLVED" if unknown_g or unknown_p else
                          "VALIDATED" if r is not None and p is not None else "NOT_APPLICABLE",
                          unresolvedCount=len(unknown_g)+len(unknown_p))
    for n, (feature, mode) in FEATURES.items():
        expected = {g for g, a in gs.items() if feature in a["features"] and a["features"][feature] is not None}
        correct, unknown = set(), set()
        for g in expected:
            verdict = fields[g].get(feature)
            if verdict == "CORRECT": correct.add(g)
            elif verdict == "UNKNOWN" or g in unknown_g: unknown.add(g)
            elif g in matched_g and verdict is None:
                # A FULL adjudication covers all required fields.
                correct.add(g)
        metrics[mid(n)] = ratio(len(correct), len(expected), len(unknown), mode)
    for n in (23, 24, 25, 30):
        name = SPECIAL[n]
        if n == 25:
            metrics[mid(n)] = ratio(len(duplicates), len(ps))
            continue
        obligations = ([dict(id=p) for p in ps] if n == 23 else
            [dict(id=p) for p, v in ps.items() if v.get("disposition") == "NO_REQUIREMENT"] if n == 24 else
            gold.get("obligations", {}).get(name))
        if obligations is None:
            metrics[mid(n)] = ratio(0, 0, reason="EVIDENCE_SET_UNAVAILABLE")
            continue
        expected = set(index(obligations, name))
        decisions = judgments.get(name, {})
        if set(decisions)-expected or any(v not in ("YES", "NO", "UNKNOWN") for v in decisions.values()):
            raise ValueError("invalid metric judgments")
        yes = {k for k in expected if decisions.get(k) == "YES"}
        unknown = {k for k in expected if decisions.get(k) not in ("YES", "NO")}
        metrics[mid(n)] = ratio(len(yes), len(expected), len(unknown))
    strata = {}
    for field in ("ip", "difficulty", "documentId", "severity"):
        groups = defaultdict(set)
        for g, a in gs.items():
            groups[str(a.get(field, "UNKNOWN"))].add(g)
        strata[field] = {k: ratio(len(v & matched_g), len(v), len(v & unknown_g)) for k, v in groups.items()}
    return dict(metrics=metrics, strata=strata, matchedGold=sorted(matched_g), matchedPredictions=sorted(matched_p),
                unresolvedGold=sorted(unknown_g), unresolvedPredictions=sorted(unknown_p),
                duplicatePredictions=sorted(duplicates), missedGold=sorted(set(gs)-matched_g-unknown_g),
                unmatchedPredictions=sorted(set(ps)-matched_p-unknown_p))


def db_open(root):
    rel = ".sael/coverage/evaluation.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS objects(kind TEXT,id TEXT,body TEXT,author TEXT,reviewer TEXT,PRIMARY KEY(kind,id));
      CREATE TABLE IF NOT EXISTS events(kind TEXT,id TEXT,actor TEXT,reason TEXT,at REAL);
      CREATE INDEX IF NOT EXISTS object_kind ON objects(kind,id);
    """)
    return db


def human(actor):
    return isinstance(actor, str) and bool(actor.strip()) and actor.lower() != "ai" and not actor.lower().startswith("ai:")


def load(db, kind, ident, approved=True):
    row = db.execute("SELECT body,author,reviewer FROM objects WHERE kind=? AND id=?", (kind, ident)).fetchone()
    if not row or digest(json.loads(row[0])) != ident or (approved and not row[2]):
        raise ValueError(kind + " unavailable or unapproved")
    return json.loads(row[0]), row[1]


def put(db, kind, body, actor, reason):
    ident = digest(body)
    db.execute("INSERT OR IGNORE INTO objects VALUES (?,?,?,?,NULL)", (kind, ident, canonical(body), actor))
    db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (kind, ident, actor, reason, time.time()))
    return ident


def check_partition(db, body):
    series = {d["seriesId"] for d in body["documents"]}
    hashes = {d["sha256"] for d in body["documents"]}
    for raw, in db.execute("SELECT body FROM objects WHERE kind='dataset' AND reviewer IS NOT NULL"):
        other = json.loads(raw)
        if other["partition"] != body["partition"] and (series & {d["seriesId"] for d in other["documents"]}
                or hashes & {d["sha256"] for d in other["documents"]}):
            raise ValueError("document series or source crosses dataset partitions")


def authorize_dataset(root, body):
    if body.get("partition") != "HOLDOUT":
        return
    from golden_workbench import authorize
    authorize(root, dict(cases=[dict(partition="HOLDOUT", source=d) for d in body["documents"]]))


def authorize_object(root, db, kind, body):
    if kind == "dataset":
        authorize_dataset(root, body)
    elif kind in ("run", "alignment", "report"):
        gold, _ = load(db, "dataset", body["datasetId"], approved=False)
        authorize_dataset(root, gold)


def run_body(root, db, p):
    gold, _ = load(db, "dataset", p.get("datasetId"))
    authorize_dataset(root, gold)
    dataset_body(root, gold)
    config = p.get("configuration") or {}
    required = ("variant", "modelProfile", "promptRevision", "skillRevision", "segmentation",
                "contextPolicy", "passPolicy", "retryPolicy", "harnessRevision")
    if any(not config.get(k) for k in required) or config["variant"] not in CONFIGS:
        raise ValueError("complete comparison configuration required")
    mode = p.get("budgetMode")
    if mode not in ("FIXED_BUDGET", "FIXED_QUALITY"):
        raise ValueError("budget comparison mode required")
    if not p.get("budget"):
        raise ValueError("comparison budget or quality target required")
    status = p.get("status")
    if status not in ("COMPLETE", "FAILED", "INTERRUPTED", "UNEXECUTABLE"):
        raise ValueError("run status required")
    repetition = p.get("repetition")
    if type(repetition) is not int or repetition < 1:
        raise ValueError("positive repetition required")
    raw_path = check_relative_path(root, p.get("rawPath"))
    if not raw_path.is_file() or raw_path.stat().st_size > 32*1024*1024:
        raise ValueError("bounded local raw output required")
    import hashlib
    raw = raw_path.read_bytes()
    raw_hash = hashlib.sha256(raw).hexdigest()
    if p.get("rawSha256") and p["rawSha256"] != raw_hash:
        raise ValueError("raw output hash mismatch")
    output = json.loads(raw)
    if not isinstance(output, dict):
        raise ValueError("raw output must be a JSON object")
    predictions = index(output.get("predictions", []), "prediction")
    if status == "COMPLETE" and "predictions" not in output:
        raise ValueError("prediction output missing")
    for item in predictions.values():
        if not isinstance(item.get("features"), dict) or not item.get("evidence"):
            raise ValueError("prediction features and source evidence required")
    resources = p.get("resources") or {}
    for k, v in resources.items():
        if k not in ("wallSeconds", "aiCalls", "inputTokens", "outputTokens", "humanSeconds", "solverSeconds",
                     "cpuSeconds", "peakBytes", "retries", "failures", "cost") or \
                (v is not None and (type(v) not in (int, float) or not math.isfinite(v) or v < 0)):
            raise ValueError("invalid resource measurement")
    quality = p.get("resourceQuality") or {}
    if any(v not in ("MEASURED", "ESTIMATED", "UNKNOWN") for v in quality.values()):
        raise ValueError("invalid resource provenance")
    return dict(datasetId=p["datasetId"], configuration=config, budgetMode=mode, budget=p.get("budget"),
                status=status, repetition=repetition, rawPath=p["rawPath"], rawSha256=raw_hash,
                predictions=list(predictions.values()), resources=resources, resourceQuality=quality, version=VERSION)


def candidates(gold, run, limit=100):
    # An evidence key narrows the review queue. It never determines a correct match.
    by_evidence = defaultdict(list)
    for p in run["predictions"]:
        for e in p.get("evidence", []):
            by_evidence[canonical(e)].append(p["id"])
    out = []
    for g in gold["atoms"]:
        matches = sorted({p for e in g["evidence"] for p in by_evidence.get(canonical(e), [])})
        if matches:
            out.append(dict(goldId=g["id"], predictionIds=matches[:50], verdict="UNKNOWN"))
        if len(out) >= limit:
            break
    return out


def comparison(reports):
    if not reports:
        raise ValueError("evaluation reports required")
    same = {(r["datasetId"], r["version"], r["budgetMode"]) for r in reports}
    if len(same) != 1:
        raise ValueError("dataset, evaluator and budget mode must match")
    if len({canonical(r["budget"]) for r in reports}) != 1:
        raise ValueError("comparison budget or quality target differs")
    groups = defaultdict(list)
    repetitions = set()
    for r in reports:
        config = digest(r["configuration"])
        key = config, r["repetition"]
        if key in repetitions:
            raise ValueError("duplicate configuration repetition")
        repetitions.add(key)
        groups[config].append(r)
    result = []
    for config, rows in groups.items():
        measures = {}
        for n in range(1, 31):
            vals = [r["score"]["metrics"][mid(n)]["value"] for r in rows if r["status"] == "COMPLETE"
                    and r["score"]["metrics"][mid(n)]["state"] == "VALIDATED"]
            measures[mid(n)] = dict(count=len(vals), mean=statistics.mean(vals) if vals else None,
                median=statistics.median(vals) if vals else None, minimum=min(vals) if vals else None,
                maximum=max(vals) if vals else None, stdev=statistics.stdev(vals) if len(vals)>1 else None)
        result.append(dict(configurationId=config, configuration=rows[0]["configuration"], runs=len(rows),
            statuses=dict(Counter(r["status"] for r in rows)), metrics=measures,
            resources=[r["resources"] for r in rows], criticalMisses=[r["criticalMisses"] for r in rows],
            documentMacroRecall=[statistics.mean(v["value"] for v in r["score"]["strata"]["documentId"].values()
                if v["value"] is not None) if r["status"] == "COMPLETE" and r["score"]["strata"]["documentId"] else None
                for r in rows]))
    baseline = next(iter(groups.values()))
    paired = []
    for config, rows in list(groups.items())[1:]:
        by_rep = {r["repetition"]: r for r in baseline if r["status"] == "COMPLETE"}
        differences = defaultdict(list)
        for r in rows:
            b = by_rep.get(r["repetition"])
            if not b or r["status"] != "COMPLETE":
                continue
            before, after = (v["score"]["strata"]["documentId"] for v in (b, r))
            for doc in before.keys() & after.keys():
                if before[doc]["value"] is not None and after[doc]["value"] is not None:
                    differences[doc].append(after[doc]["value"] - before[doc]["value"])
        vals = [statistics.mean(v) for v in differences.values()]
        interval = None
        if len(vals) >= 5:
            import random
            rng = random.Random(0)
            samples = sorted(statistics.mean(rng.choices(vals, k=len(vals))) for _ in range(1000))
            interval = [samples[24], samples[974]]
        paired.append(dict(configurationId=config, documents=len(vals),
            meanRecallDelta=statistics.mean(vals) if vals else None, documentBootstrap95=interval))
    return dict(groups=result, version=VERSION, datasetId=reports[0]["datasetId"],
                budgetMode=reports[0]["budgetMode"], paired=paired, warning="Failed runs remain in run counts.")


def structural(root, scope, selection, gold):
    if not selection:
        return None
    if {d.get("sha256") for d in gold["documents"]} != {d.get("sha256") for d in scope["documents"]}:
        return None
    from coverage_workbench import open_db as coverage_db, _row
    from coverage_sources import describe
    from reference_workbench import scope_binding
    binding = scope_binding(scope)
    db = coverage_db(root)
    try:
        s = _row(db, binding, selection)
        d, _ = describe(root, scope, binding, s["family"], s["selection"])
        token = db.execute("SELECT source FROM snapshots WHERE binding=? AND id=?", (binding, selection)).fetchone()[0]
        if s["family"] != "COV-005" or s["axis"] != "PROCESSED" or s["status"] != "PUBLISHED" or \
                s["state"] != "FIXED" or token != d["token"] or s["stats"]["issues"]:
            return None
        st = s["stats"]
        return ratio(st["numerator"], st["denominator"], reason="COVERAGE:" + selection)
    finally:
        db.close()


def action(root, scope, operation, actor, reason, payload):
    db = db_open(root)
    try:
        if not human(actor) or not reason:
            raise ValueError("human actor and reason required")
        if operation == "eval-catalog":
            return dict(version=VERSION, metrics=[dict(id=mid(n), name=name) for n, name in enumerate(NAMES, 1)],
                        variants=CONFIGS)
        if operation == "eval-history":
            return dict(objects=[dict(kind=k, id=i, author=a, reviewer=r) for k, i, a, r in db.execute(
                "SELECT kind,id,author,reviewer FROM objects ORDER BY rowid DESC LIMIT 100")])
        if operation in ("eval-dataset-preview", "eval-dataset-save", "eval-run-preview", "eval-run-save",
                         "eval-alignment-preview", "eval-alignment-save"):
            kind = operation.split("-")[1]
            p = payload.get("body") if operation.endswith("save") else payload
            if kind == "dataset":
                body = dataset_body(root, p)
                check_partition(db, body)
            elif kind == "run":
                body = run_body(root, db, p)
            else:
                gold, _ = load(db, "dataset", p.get("datasetId"))
                authorize_dataset(root, gold)
                run, _ = load(db, "run", p.get("runId"))
                if run["datasetId"] != p["datasetId"]:
                    raise ValueError("alignment dataset mismatch")
                groups = p.get("groups") or []
                judgments = p.get("judgments") or {}
                unmatched_gold = p.get("unmatchedGold") or []
                unmatched_pred = p.get("unmatchedPredictions") or []
                score(gold, run, dict(groups=groups, judgments=judgments, unmatchedGold=unmatched_gold,
                                      unmatchedPredictions=unmatched_pred))
                body = dict(datasetId=p["datasetId"], runId=p["runId"], groups=groups, judgments=judgments,
                            unmatchedGold=unmatched_gold, unmatchedPredictions=unmatched_pred,
                            version=VERSION, coverageSnapshot=p.get("coverageSnapshot"))
            ident = digest(body)
            token = digest([kind, ident, actor, reason])
            if operation.endswith("preview"):
                return dict(id=ident, previewDigest=token, kind=kind,
                    summary=dict(revision=body.get("revision"), status=body.get("status"),
                                 atoms=len(body.get("atoms", [])), predictions=len(body.get("predictions", [])),
                                 groups=len(body.get("groups", []))))
            if payload.get("previewDigest") != token:
                raise ValueError("evaluation object preview changed")
            return dict(id=put(db, kind, body, actor, reason), kind=kind)
        if operation in ("eval-review-preview", "eval-review"):
            kind, ident = payload.get("kind"), payload.get("id")
            if kind not in ("dataset", "run", "alignment"):
                raise ValueError("invalid review kind")
            body, author = load(db, kind, ident, approved=False)
            if author == actor:
                raise ValueError("independent reviewer required")
            if operation == "eval-review":
                db.execute("BEGIN IMMEDIATE")
            if kind == "dataset":
                dataset_body(root, body)
                check_partition(db, body)
            elif kind == "run":
                run_body(root, db, body)
            else:
                gold, _ = load(db, "dataset", body["datasetId"])
                run, _ = load(db, "run", body["runId"])
                dataset_body(root, gold)
                run_body(root, db, run)
            token = digest([kind, ident, actor, reason, "REVIEW"])
            if operation.endswith("preview"):
                return dict(previewDigest=token, kind=kind, id=ident)
            if payload.get("previewDigest") != token:
                raise ValueError("review preview changed")
            db.execute("UPDATE objects SET reviewer=? WHERE kind=? AND id=? AND reviewer IS NULL", (actor, kind, ident))
            db.execute("INSERT INTO events VALUES (?,?,?,?,?)", ("review:" + kind, ident, actor, reason, time.time()))
            db.commit()
            return dict(id=ident, reviewed=True)
        if operation == "eval-score":
            alignment, _ = load(db, "alignment", payload.get("alignmentId"))
            gold, _ = load(db, "dataset", alignment["datasetId"])
            dataset_body(root, gold)
            run, _ = load(db, "run", alignment["runId"])
            check = run_body(root, db, run)
            if check["rawSha256"] != run["rawSha256"]:
                raise ValueError("raw output changed")
            result = score(gold, run, alignment)
            st = structural(root, scope, alignment.get("coverageSnapshot"), gold)
            if st is not None:
                result["metrics"][mid(30)] = st
            missed = set(result["missedGold"])
            unresolved = set(result["unresolvedGold"])
            report = dict(datasetId=alignment["datasetId"], runId=alignment["runId"], alignmentId=payload["alignmentId"],
                configuration=run["configuration"], budgetMode=run["budgetMode"], budget=run["budget"],
                status=run["status"], repetition=run["repetition"], resources=run["resources"],
                resourceQuality=run["resourceQuality"], score=result, version=VERSION,
                criticalMisses=[a["id"] for a in gold["atoms"] if a.get("severity") in ("CRITICAL", "HIGH")
                    and a["id"] in missed],
                criticalUnresolved=[a["id"] for a in gold["atoms"] if a.get("severity") in ("CRITICAL", "HIGH")
                    and a["id"] in unresolved])
            ident = digest(report)
            db.execute("INSERT OR IGNORE INTO objects VALUES ('report',?,?,?,NULL)", (ident, canonical(report), "SYSTEM:" + VERSION))
            return dict(reportId=ident, report=dict(metrics=result["metrics"], criticalMisses=report["criticalMisses"],
                unresolvedGold=len(result["unresolvedGold"]), missedGold=len(result["missedGold"])))
        if operation == "eval-compare":
            ids = payload.get("reportIds") or []
            if len(ids) > 100 or len(set(ids)) != len(ids):
                raise ValueError("invalid report selection")
            reports = [load(db, "report", i, approved=False)[0] for i in ids]
            checked = set()
            for report in reports:
                if report["runId"] not in checked:
                    run, _ = load(db, "run", report["runId"])
                    gold, _ = load(db, "dataset", report["datasetId"])
                    dataset_body(root, gold)
                    run_body(root, db, run)
                    checked.add(report["runId"])
            return comparison(reports)
        if operation in ("eval-detail", "eval-candidates"):
            if operation == "eval-detail":
                body = load(db, payload.get("kind"), payload.get("id"), approved=False)[0]
                authorize_object(root, db, payload.get("kind"), body)
                offset = payload.get("offset", 0)
                if type(offset) is not int or offset < 0:
                    raise ValueError("invalid offset")
                if payload.get("kind") == "report":
                    s = body["score"]
                    field = payload.get("field", "missedGold")
                    if field not in ("missedGold", "unmatchedPredictions", "unresolvedGold", "unresolvedPredictions",
                                     "duplicatePredictions", "matchedGold", "matchedPredictions"):
                        raise ValueError("invalid report field")
                    return dict(field=field, total=len(s[field]), items=s[field][offset:offset+100])
                field = payload.get("field", "atoms" if payload.get("kind") == "dataset" else "predictions")
                if field not in ("atoms", "predictions", "groups"):
                    raise ValueError("invalid detail field")
                rows = body.get(field, [])
                return dict(field=field, total=len(rows), items=rows[offset:offset+100])
            gold, _ = load(db, "dataset", payload.get("datasetId"))
            authorize_dataset(root, gold)
            run, _ = load(db, "run", payload.get("runId"))
            if run["datasetId"] != payload["datasetId"]:
                raise ValueError("dataset mismatch")
            return dict(candidates=candidates(gold, run))
        raise ValueError("unknown evaluation operation")
    finally:
        db.close()
