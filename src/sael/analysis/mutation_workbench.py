"""SEC-031 bounded, immutable specification mutation plans and review."""
import hashlib
import json
import sqlite3
import time

from ai_task_planner import canonical, digest
from security_confidentiality import check_relative_path
import golden_workbench as golden
import spec_mutation as base
import structured_mutation as typed


def db_open(root):
    rel = ".sael/coverage/mutations.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY,body TEXT,author TEXT,cursor INTEGER,total INTEGER);
      CREATE TABLE IF NOT EXISTS mutants(plan TEXT,ordinal INTEGER,id TEXT,body TEXT,review TEXT,reviewer TEXT,
        PRIMARY KEY(plan,ordinal),UNIQUE(plan,id));
      CREATE INDEX IF NOT EXISTS mutant_digest ON mutants(plan,json_extract(body,'$.mutatedDigest'));
      CREATE TABLE IF NOT EXISTS outcomes(plan TEXT,id TEXT,body TEXT,actor TEXT,PRIMARY KEY(plan,id));
      CREATE TABLE IF NOT EXISTS events(plan TEXT,kind TEXT,actor TEXT,reason TEXT,at REAL);
    """)
    return db


def event(db, pid, kind, actor, reason):
    db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (pid, kind, actor, reason, time.time()))


def source(root, draft_id, case_id):
    db = golden.db_open(root)
    try:
        draft = golden.get(db, draft_id)
        golden.authorize(root, draft["body"])
        golden.validate(root, draft["body"])
        if not draft["decision"] or draft["decision"]["state"] != "APPROVED":
            raise ValueError("approved golden revision required")
        case = next((c for c in draft["body"]["cases"] if c["caseId"] == case_id), None)
        if not case:
            raise ValueError("golden case unavailable")
        items = golden.difference_items(draft["body"], draft["annotation"])
        case = dict(case, objects=golden.reconciled_objects(case, items, draft["decision"]["decisions"]))
        path = check_relative_path(root, case["source"]["path"])
        if path.stat().st_size > 4*1024*1024:
            raise ValueError("use a bounded source span artifact")
        text = path.read_bytes().decode("utf8")
        if hashlib.sha256(text.encode("utf8")).hexdigest() != case["source"]["sha256"]:
            raise ValueError("source hash mismatch")
        return case, text
    finally:
        db.close()


def load_plan(db, pid):
    row = db.execute("SELECT body,author,cursor,total FROM plans WHERE id=?", (pid,)).fetchone()
    if not row or digest(json.loads(row[0])) != pid:
        raise ValueError("mutation plan unavailable or changed")
    return json.loads(row[0]), row[1], row[2], row[3]


def reconstruct(root, plan, rec):
    case, text = source(root, plan["draftId"], plan["caseId"])
    if base.sha(text) != rec["sourceDigest"] or not (rec.get("patch") or rec.get("patches")):
        raise ValueError("mutation source or patch unavailable")
    changed = text
    for p in rec.get("patches") or [rec["patch"]]:
        if changed[p["start"]:p["end"]] != p["before"]:
            raise ValueError("mutation span changed")
        changed = changed[:p["start"]] + p["after"] + changed[p["end"]:]
    if base.sha(changed) != rec["mutatedDigest"]:
        raise ValueError("mutation digest changed")
    return case, text, changed


def validate_outcome_matches(outcome, expected_refs, pairs, report, run):
    """Require adjudicated, one-to-one detections for a measured mutation result."""
    if not isinstance(pairs, list) or any(not isinstance(p, dict) for p in pairs):
        raise ValueError("invalid finding correspondence")
    expected = set(expected_refs)
    predicted = {v["id"] for v in run["predictions"]}
    matched = set(report["score"]["matchedPredictions"])
    refs = [p.get("expectedRef") for p in pairs]
    ids = [p.get("predictionId") for p in pairs]
    if (not all(isinstance(v, str) and v for v in refs + ids) or
            len(set(refs)) != len(refs) or len(set(ids)) != len(ids) or
            not set(refs) <= expected or not set(ids) <= predicted & matched):
        raise ValueError("finding correspondence required")
    if outcome == "KILLED" and (not expected or set(refs) != expected):
        raise ValueError("killed requires all expected findings")
    if outcome == "PARTIAL" and not (set(refs) and set(refs) < expected):
        raise ValueError("partial requires a proper subset of expected findings")
    if outcome == "SURVIVED" and (pairs or report["score"].get("unresolvedPredictions")):
        raise ValueError("survived requires resolved findings without detection")


def validate_target_alignment(outcome, expected_refs, pairs, report, dataset, alignment, mutated_digest):
    """Bind adjudication to the actual mutant's gold atoms and approved match groups."""
    target_docs = {d["id"] for d in dataset["documents"] if d["sha256"] == mutated_digest}
    target_gold = {a["id"] for a in dataset["atoms"] if a["documentId"] in target_docs}
    expected = set(expected_refs)
    if not expected or not expected <= target_gold:
        raise ValueError("expected findings must belong to the mutated document")
    full_groups = [g for g in alignment["groups"] if g["verdict"] == "FULL"]
    matched_gold = set(report["score"]["matchedGold"])
    for pair in pairs:
        ref, pred = pair["expectedRef"], pair["predictionId"]
        if ref not in matched_gold or not any(ref in g["goldIds"] and pred in g["predictionIds"]
                                             for g in full_groups):
            raise ValueError("finding correspondence does not match the approved target alignment")
    if outcome == "SURVIVED" and not expected <= set(report["score"]["missedGold"]):
        raise ValueError("survived requires all target findings to be adjudicated missed")


def action(root, operation, actor, reason, p):
    if not golden.human(actor) or not reason:
        raise ValueError("human actor and reason required")
    db = db_open(root)
    try:
        if operation == "mutation-catalog":
            return dict(operators=typed.registry(), modes=base.MODES)
        if operation == "mutation-plan":
            case, text = source(root, p.get("draftId"), p.get("caseId"))
            ops = p.get("operators") or []
            if not ops or len(set(ops)) != len(ops) or any(o not in base.REGISTRY for o in ops):
                raise ValueError("unique operator IDs required")
            chains = p.get("chains") or []
            if not isinstance(chains, list) or any(not isinstance(c, list) or not 2 <= len(c) <= 4 or
                    any(o not in base.REGISTRY for o in c) for c in chains):
                raise ValueError("invalid higher-order operator chains")
            if len({tuple(c) for c in chains}) != len(chains):
                raise ValueError("duplicate higher-order operator chains")
            seed, count = p.get("seed", 1), p.get("count", len(ops))
            mode = p.get("mode", "BLIND_REVIEW")
            if type(seed) is not int or type(count) is not int or not 1 <= count <= 10000 or mode not in base.MODES:
                raise ValueError("invalid mutation bounds")
            nodes = p.get("nodes") or []
            if not isinstance(nodes, list) or len(nodes) > 10000:
                raise ValueError("bounded typed nodes required")
            body = dict(draftId=p["draftId"], caseId=p["caseId"], familyId=case["seriesId"],
                partition=case["partition"], sourceDigest=base.sha(text), nodes=nodes, operators=sorted(ops), chains=chains,
                seed=seed, count=count, mode=mode, version="typed-span-1")
            pid = digest(body)
            token = digest([pid, actor, reason])
            if p.get("previewDigest") is None:
                return dict(planId=pid, previewDigest=token, candidates=count, sourceDigest=body["sourceDigest"])
            if p["previewDigest"] != token:
                raise ValueError("mutation plan preview changed")
            db.execute("INSERT OR IGNORE INTO plans VALUES (?,?,?,0,?)", (pid, canonical(body), actor, count))
            event(db, pid, "PLANNED", actor, reason)
            return dict(planId=pid, cursor=0, total=count)
        if operation == "mutation-history":
            return dict(plans=[dict(planId=i, cursor=c, total=t) for i,c,t in db.execute(
                "SELECT id,cursor,total FROM plans ORDER BY rowid DESC LIMIT 100")])
        pid = p.get("planId")
        plan, author, cursor, total = load_plan(db, pid)
        case, text = source(root, plan["draftId"], plan["caseId"])
        if base.sha(text) != plan["sourceDigest"]:
            raise ValueError("source changed")
        if operation == "mutation-step":
            limit = p.get("limit", 100)
            if type(limit) is not int or not 1 <= limit <= 100:
                raise ValueError("invalid batch")
            db.execute("BEGIN IMMEDIATE")
            try:
                _, _, cursor, total = load_plan(db, pid)
                end = min(total, cursor + limit)
                for i in range(cursor, end):
                    choices = [[o] for o in plan["operators"]] + plan["chains"]
                    ops = choices[i % len(choices)]
                    artifact = dict(text=text, nodes=plan["nodes"])
                    seed = plan["seed"] + i // len(choices)
                    rec = typed.mutate(artifact, ops[0], seed) if len(ops) == 1 else typed.chain(artifact, ops, seed)
                    rec.update(familyId=plan["familyId"], baseCaseRef=plan["caseId"], evaluationMode=plan["mode"],
                               detectability="UNCERTAIN", reviewState="DRAFT")
                    rec.pop("mutatedText", None)
                    rec.pop("updatedFields", None)
                    dg = rec.get("mutatedDigest")
                    if dg and db.execute("SELECT 1 FROM mutants WHERE plan=? AND json_extract(body,'$.mutatedDigest')=?",
                                         (pid, dg)).fetchone():
                        rec["validity"] = "DUPLICATE"
                    ident = rec.get("mutationId") or "NA-" + digest([pid, i])
                    rec["mutationId"] = ident
                    db.execute("INSERT INTO mutants VALUES (?,?,?,?,NULL,NULL)", (pid, i, ident, canonical(rec)))
                db.execute("UPDATE plans SET cursor=? WHERE id=?", (end, pid))
                event(db, pid, "BATCH", actor, reason)
                db.commit()
                return dict(planId=pid, cursor=end, total=total)
            except BaseException:
                db.rollback()
                raise
        if operation == "mutation-page":
            offset = p.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("invalid offset")
            return dict(items=[dict(ordinal=i, record=json.loads(b), review=json.loads(r) if r else None)
                for i,b,r in db.execute("SELECT ordinal,body,review FROM mutants WHERE plan=? ORDER BY ordinal LIMIT 50 OFFSET ?",
                                       (pid, offset))], cursor=cursor, total=total)
        if operation == "mutation-score":
            records, outcomes = [], {}
            for ident, raw, review in db.execute("SELECT id,body,review FROM mutants WHERE plan=?", (pid,)):
                rec = json.loads(raw)
                if review:
                    rec.update(json.loads(review))
                records.append(rec)
            for ident, raw in db.execute("SELECT id,body FROM outcomes WHERE plan=?", (pid,)):
                outcomes[ident] = json.loads(raw)["outcome"]
            return dict(score=base.score(records, outcomes), generated=cursor, planned=total)
        if operation == "mutation-blind-set":
            if plan["mode"] != "BLIND_REVIEW":
                raise ValueError("blind mode required")
            ids = p.get("mutationIds") or []
            if not 1 <= len(ids) <= 100 or len(set(ids)) != len(ids):
                raise ValueError("bounded unique mutation selection required")
            records = []
            for ident in ids:
                row = db.execute("SELECT body,review FROM mutants WHERE plan=? AND id=?", (pid, ident)).fetchone()
                if not row or not row[1] or json.loads(row[1])["validity"] != "VALID":
                    raise ValueError("approved mutation required")
                rec = json.loads(row[0])
                _, _, changed = reconstruct(root, plan, rec)
                records.append(dict(rec, validity="VALID", mutatedText=changed))
            clean = [text] if p.get("includeClean", True) else []
            packages, key = base.mixed_blind_set(records, clean, plan["seed"])
            if len(key) != len(packages):
                raise ValueError("duplicate blind package")
            ident = digest([pid, key])
            db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (pid, "BLIND_SET:" + ident, actor,
                canonical(key), time.time()))
            return dict(packages=packages, externalTransmission=False)
        row = db.execute("SELECT body,review,reviewer FROM mutants WHERE plan=? AND id=?", (pid, p.get("mutationId"))).fetchone()
        if not row:
            raise ValueError("mutation unavailable")
        rec, review = json.loads(row[0]), json.loads(row[1]) if row[1] else None
        if operation == "mutation-detail":
            _, before, after = reconstruct(root, plan, rec)
            return dict(record=rec, review=review, before=before, after=after)
        if operation == "mutation-materialize":
            if not review or review["validity"] != "VALID":
                raise ValueError("approved valid mutation required")
            _, _, changed = reconstruct(root, plan, rec)
            rel = ".sael-workbench/mutation-artifacts/" + rec["mutatedDigest"] + ".txt"
            path = check_relative_path(root, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = changed.encode("utf8")
            if path.exists():
                if path.read_bytes() != raw:
                    raise ValueError("derived artifact changed")
            else:
                with path.open("xb") as f:
                    f.write(raw)
            event(db, pid, "MATERIALIZED", actor, reason)
            return dict(path=rel, sha256=rec["mutatedDigest"], derived=True)
        if operation == "mutation-differential-package":
            if plan["mode"] != "DIFFERENTIAL_REVIEW" or not review or review["validity"] != "VALID":
                raise ValueError("approved differential mutation required")
            _, before, after = reconstruct(root, plan, rec)
            return dict(packageId="P-" + digest([base.sha(before), base.sha(after)])[:16], before=before,
                        after=after, externalTransmission=False)
        if operation in ("mutation-review-preview", "mutation-review"):
            if actor == author or review:
                raise ValueError("independent mutation reviewer required")
            validity, detect = p.get("validity"), p.get("detectability")
            if validity not in ("VALID", "EQUIVALENT", "INVALID", "UNRESOLVED") or detect not in base.DETECTABILITY or not p.get("basis"):
                raise ValueError("validity, detectability and evidence basis required")
            case_ids = {o["id"] for o in case["objects"]}
            if validity == "VALID" and (rec["validity"] != "UNRESOLVED" or not p.get("expectedFindingRefs") or
                                        set(p["expectedFindingRefs"])-case_ids):
                raise ValueError("valid mutation requires a changed artifact and expected findings")
            body = dict(validity=validity, detectability=detect, basis=p["basis"],
                        expectedFindingRefs=p.get("expectedFindingRefs", []), reviewState="APPROVED")
            token = digest([pid, rec["mutationId"], body, actor, reason])
            if operation.endswith("preview"):
                return dict(previewDigest=token, review=body)
            if p.get("previewDigest") != token:
                raise ValueError("review preview changed")
            db.execute("UPDATE mutants SET review=?,reviewer=? WHERE plan=? AND id=? AND review IS NULL",
                       (canonical(body), actor, pid, rec["mutationId"]))
            event(db, pid, "REVIEWED", actor, reason)
            return dict(reviewed=True)
        if operation == "mutation-blind-package":
            if plan["mode"] != "BLIND_REVIEW" or not review or review["validity"] != "VALID":
                raise ValueError("approved blind mutation required")
            _, _, changed = reconstruct(root, plan, rec)
            pkg = dict(packageId="P-" + base.sha(changed)[:12], text=changed)
            if base.check_no_answer_in_package(pkg):
                raise ValueError("answer leakage")
            return pkg
        if operation in ("mutation-outcome-preview", "mutation-outcome"):
            if not review or review["validity"] != "VALID" or review["detectability"] != "DETECTABLE" or actor in (author, row[2]):
                raise ValueError("independent outcome adjudication required")
            outcome = p.get("outcome")
            if outcome not in base.OUTCOMES or not p.get("evidence"):
                raise ValueError("outcome evidence required")
            if outcome in ("KILLED", "PARTIAL", "SURVIVED"):
                import evaluation_workbench as ev
                edb = ev.db_open(root)
                try:
                    report, _ = ev.load(edb, "report", p.get("reportId"), approved=False)
                    dataset, _ = ev.load(edb, "dataset", report["datasetId"])
                    run, _ = ev.load(edb, "run", report["runId"])
                    alignment, _ = ev.load(edb, "alignment", report["alignmentId"])
                    ev.dataset_body(root, dataset)
                    current_run = ev.run_body(root, edb, run)
                    if current_run["rawSha256"] != run["rawSha256"]:
                        raise ValueError("evaluation raw output changed")
                    if rec.get("mutatedDigest") not in {d["sha256"] for d in dataset["documents"]}:
                        raise ValueError("evaluation does not cover the mutated artifact")
                    if report["status"] != "COMPLETE":
                        raise ValueError("complete evaluation run required")
                    validate_outcome_matches(outcome, review["expectedFindingRefs"],
                                             p.get("findingMatches") or [], report, run)
                    validate_target_alignment(outcome, review["expectedFindingRefs"],
                                              p.get("findingMatches") or [], report, dataset,
                                              alignment, rec["mutatedDigest"])
                finally:
                    edb.close()
            body = dict(outcome=outcome, evidence=p["evidence"], reason=reason)
            body.update(reportId=p.get("reportId"), findingMatches=p.get("findingMatches") or [])
            token = digest([pid, rec["mutationId"], body, actor])
            if operation.endswith("preview"):
                return dict(previewDigest=token)
            if p.get("previewDigest") != token:
                raise ValueError("outcome preview changed")
            db.execute("INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?)", (pid, rec["mutationId"], canonical(body), actor))
            event(db, pid, "OUTCOME", actor, reason)
            return dict(saved=True)
        raise ValueError("unknown mutation operation")
    finally:
        db.close()
