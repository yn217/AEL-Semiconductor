"""Source-bound finding integration and review journal for SEC-024."""
import json
import sqlite3

import ai_task_planner as planner
import finding_ledger as ledger
from combination_workbench import bound_evidence
from reference_workbench import scope_binding
from security_confidentiality import check_relative_path
from planner_workbench import readonly
from semantic_graph_workbench import PATTERN_REVISION, load_version

VERSION = "SEC024-1"
REVIEW_AXES = ("otherChapter", "exception", "priority", "scope", "type", "timing", "interpretation",
               "reachability", "assumptions", "formalization", "verification")


def graph_run_summary(db, binding, run):
    """Validate the entire continuation chain before accepting a graph result."""
    current, seen, first = run, set(), None
    while current:
        if current in seen or len(seen) >= 10000:
            raise ValueError("invalid graph exploration chain")
        seen.add(current)
        row = db.execute("SELECT summary FROM explorations WHERE id=?", (current,)).fetchone()
        if not row:
            raise ValueError("search run unavailable")
        summary = json.loads(row[0])
        if summary.get("patternRevision") != PATTERN_REVISION or summary.get("binding", binding) != binding:
            raise ValueError("graph exploration scope or version mismatch")
        if first is None:
            first = summary
        elif any(summary[k] != first[k] for k in ("graphDigest", "patternRevision", "policy")):
            raise ValueError("graph exploration chain changed")
        parent = summary.get("parentRunId")
        if not parent:
            if current != planner.digest([binding, summary["graphDigest"], PATTERN_REVISION, summary["policy"]]):
                raise ValueError("graph exploration scope or version mismatch")
            break
        row = db.execute("SELECT summary FROM explorations WHERE id=?", (parent,)).fetchone()
        if not row:
            raise ValueError("graph exploration parent unavailable")
        cursor = json.loads(row[0]).get("cursor")
        if not cursor or current != planner.digest([parent, cursor, summary["policy"]]):
            raise ValueError("graph exploration continuation mismatch")
        current = parent
    if first is None:
        raise ValueError("search run unavailable")
    return first


def search_manifest(root, binding, scope, run):
    db = readonly(check_relative_path(root, ".sael/coverage/semantic-graph.sqlite3"))
    try:
        summary = graph_run_summary(db, binding, run)
        version = db.execute("SELECT version FROM versions WHERE binding=? AND digest=?",
                             (binding, summary["graphDigest"])).fetchone()
        if not version:
            raise ValueError("search graph unavailable")
        latest = db.execute("SELECT digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1",
                            (binding,)).fetchone()
        if not latest or latest[0] != summary["graphDigest"]:
            raise ValueError("search graph changed; repeat exploration")
        graph, _ = load_version(db, binding, version[0])
        expected = {e["occurrenceId"] for e in scope["entries"]
                    if e.get("processingRole") == "PRIMARY" and e.get("occurrenceId")}
        scanned = {k for k, v in graph.get("scanReviews", {}).items()
                   if v["state"] in ("REVIEWED", "NO_RELATION")} & expected
        return dict(runId=run, graphDigest=summary["graphDigest"], searchedRanges=sorted(scanned),
                    unanalyzedRanges=sorted(expected-scanned), truncated=summary["truncated"],
                    complete=summary["complete"])
    finally:
        db.close()


def upstream(root, binding, pointer):
    """Resolve only known local stores. Client-provided results are never evidence."""
    kind = pointer.get("kind")
    stores = {"graph": "semantic-graph.sqlite3", "combination": "combinations.sqlite3",
              "sequence": "sequences.sqlite3", "formal": "formal.sqlite3"}
    if kind not in stores:
        raise ValueError("unsupported detector")
    db = readonly(check_relative_path(root, ".sael/coverage/" + stores[kind]))
    try:
        if kind == "graph":
            run = pointer.get("runId")
            summary = graph_run_summary(db, binding, run)
            ordinal = pointer.get("index")
            row = db.execute("SELECT body FROM exploration_rows WHERE id=? AND kind='findings' AND ordinal=?",
                             (run, ordinal)).fetchone()
            manifest = dict(runId=run, graphDigest=summary["graphDigest"], truncated=summary["truncated"],
                            unparsedSourceCount=summary["unparsedSourceCount"], complete=summary["complete"])
        elif kind in ("combination", "sequence"):
            run = pointer.get("runId")
            row = db.execute("SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?",
                             (binding, run, str(pointer.get("index")))).fetchone()
            manifest = None
        else:
            row = db.execute("SELECT body FROM results WHERE binding=? AND model=? AND ordinal=?",
                             (binding, pointer.get("modelDigest"), pointer.get("index"))).fetchone()
            manifest = None
        if not row:
            raise ValueError("detector result unavailable in scope")
        body = json.loads(row[0])
        if kind == "formal":
            model = db.execute("SELECT body FROM models WHERE binding=? AND digest=?",
                               (binding, pointer.get("modelDigest"))).fetchone()
            obligation = json.loads(model[0])["obligations"][pointer["index"]] if model else {}
            refs = obligation.get("evidenceRefs", [])
        elif kind == "sequence":
            idx = pointer.get("observationIndex")
            observations = body.get("observations", [])
            if type(idx) is not int or not 0 <= idx < len(observations):
                raise ValueError("sequence observation index required")
            refs = observations[idx].get("evidenceRefs", [])
        elif kind == "combination":
            idx = pointer.get("targetIndex")
            if type(idx) is not int or idx < 0:
                raise ValueError("combination target index required")
            output = db.execute("SELECT body FROM outputs WHERE binding=? AND run=? AND ordinal=? AND targetIndex=?",
                                (binding, run, str(pointer.get("index")), idx)).fetchone()
            if not output:
                raise ValueError("combination output unavailable")
            selected = json.loads(output[0])
            spec = db.execute("SELECT body FROM specs WHERE binding=? AND digest=(SELECT spec FROM runs WHERE binding=? AND id=?)",
                              (binding, binding, run)).fetchone()
            model = json.loads(spec[0]) if spec else {}
            reqs = set(selected.get("matchedRequirementRefs", [])) | set(selected.get("unresolvedReferences", []))
            refs = sorted({r for q in model.get("requirements", []) if q["id"] in reqs for r in q["evidenceRefs"]})
            body = dict(row=body, output=selected)
            # An uncovered cell also needs the explicit target and domain evidence.
            if not refs:
                refs = sorted({r for d in model.get("domains", []) for r in d.get("evidenceRefs", [])})
        else:
            refs = body.get("evidenceRefs", [])
        return dict(kind=kind, pointer=pointer, result=body, manifest=manifest,
                    evidenceRefs=refs, digest=planner.digest([binding, pointer, body, manifest]))
    finally:
        db.close()


def restore(scope, records):
    obj = ledger.FindingLedger(scope)
    obj.findings = records
    return obj


def source_basis_changed(root, binding, source):
    source = source or {}
    manifest = source.get("manifest") or {}
    try:
        if not source.get("pointer") or not source.get("digest"):
            return True
        if source.get("kind") == "graph":
            db = readonly(check_relative_path(root, ".sael/coverage/semantic-graph.sqlite3"))
            try:
                latest = db.execute("SELECT digest FROM versions WHERE binding=? ORDER BY version DESC LIMIT 1", (binding,)).fetchone()
                if not latest or latest[0] != manifest.get("graphDigest"):
                    return True
            finally:
                db.close()
        current = upstream(root, binding, source["pointer"])
        return current.get("digest") != source["digest"]
    except (OSError, sqlite3.Error, ValueError, KeyError, IndexError, TypeError):
        # A missing or unreadable detector artifact cannot preserve a prior decision.
        return True


def source_changed(root, binding, finding):
    bases = [finding.get("source")] + list(finding.get("sourceBases") or [])
    return any(source_basis_changed(root, binding, source) for source in bases)


def action(root, scope, operation, actor, reason, payload):
    binding = scope_binding(scope)
    rel = ".sael/coverage/findings.sqlite3"
    path = check_relative_path(root, rel)
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, rel + suffix)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS bindings(binding TEXT PRIMARY KEY,scope TEXT,profile TEXT,snapshot TEXT);
          CREATE TABLE IF NOT EXISTS findings(binding TEXT,id TEXT,revision INTEGER,body TEXT,identity TEXT,
            status TEXT,severity TEXT,active INTEGER,
            PRIMARY KEY(binding,id));
          CREATE INDEX IF NOT EXISTS finding_identity ON findings(binding,identity);
          CREATE INDEX IF NOT EXISTS finding_status ON findings(binding,active,status,severity);
          CREATE TABLE IF NOT EXISTS events(binding TEXT,id TEXT,revision INTEGER,body TEXT,chain TEXT,
            PRIMARY KEY(binding,id,revision));
        """)
        db.execute("INSERT OR IGNORE INTO bindings VALUES (?,?,?,?)",
                   (binding, scope["coverageScopeId"], scope["profileId"], scope["snapshotId"]))
        if operation == "finding-prior":
            rows = db.execute("SELECT binding,snapshot FROM bindings WHERE scope=? AND profile=? AND binding<>? ORDER BY snapshot LIMIT 100",
                              (scope["coverageScopeId"], scope["profileId"], binding)).fetchall()
            return dict(bindings=[dict(binding=b, snapshot=s) for b, s in rows])
        if operation == "finding-stats":
            counts = [dict(status=s, severity=v, count=n) for s, v, n in db.execute(
                "SELECT status,severity,COUNT(*) FROM findings WHERE binding=? AND active=1 GROUP BY status,severity", (binding,))]
            total = db.execute("SELECT COUNT(*) FROM findings WHERE binding=?", (binding,)).fetchone()[0]
            return dict(detected=total, active=sum(c["count"] for c in counts), counts=counts, completenessClaim=False)
        if operation == "finding-similar":
            row = db.execute("SELECT identity FROM findings WHERE binding=? AND id=?", (binding, payload["findingId"])).fetchone()
            if not row:
                raise ValueError("finding unavailable")
            return dict(ids=[r[0] for r in db.execute("SELECT id FROM findings WHERE binding=? AND identity=? AND active=1 "
                "AND id<>? ORDER BY id LIMIT 100", (binding, row[0], payload["findingId"]))])
        if operation == "finding-source":
            return upstream(root, binding, payload["source"])
        if operation == "finding-page":
            offset, limit = payload.get("offset", 0), payload.get("limit", 50)
            if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
                raise ValueError("invalid page")
            rows = db.execute("SELECT id,revision,body FROM findings WHERE binding=? ORDER BY id LIMIT ? OFFSET ?",
                              (binding, limit, offset)).fetchall()
            total = db.execute("SELECT COUNT(*) FROM findings WHERE binding=?", (binding,)).fetchone()[0]
            items = []
            for i, r, b in rows:
                f = json.loads(b)
                items.append(dict(id=i, revision=r, **{k: f.get(k) for k in
                    ("symptom", "target", "status", "severity", "rootCause", "supersededBy")}))
            return dict(total=total, items=items)
        if operation == "finding-detail":
            fid = payload["findingId"]
            row = db.execute("SELECT revision,body FROM findings WHERE binding=? AND id=?", (binding, fid)).fetchone()
            if not row:
                raise ValueError("finding unavailable")
            finding = json.loads(row[1])
            after = payload.get("after", 0)
            if type(after) is not int or not 0 <= after < row[0]:
                raise ValueError("invalid history cursor")
            prior = db.execute("SELECT chain FROM events WHERE binding=? AND id=? AND revision=?", (binding, fid, after)).fetchone()
            if after and not prior:
                raise ValueError("history cursor unavailable")
            history, previous = [], prior[0] if prior else None
            for body, chain in db.execute("SELECT body,chain FROM events WHERE binding=? AND id=? AND revision>? "
                    "ORDER BY revision LIMIT 50", (binding, fid, after)):
                event = json.loads(body)
                if planner.digest([previous, event]) != chain:
                    raise ValueError("finding history digest mismatch")
                history.append(event)
                previous = chain
            last = history[-1]["revision"] if history else after
            if last == row[0] and history[-1]["stateDigest"] != planner.digest(finding):
                raise ValueError("finding state digest mismatch")
            return dict(revision=row[0], finding=finding, sourceStale=source_changed(root, binding, finding),
                        history=history, historyNext=last if last < row[0] else None)
        if operation not in ("finding-preview", "finding-apply"):
            raise ValueError("unknown finding operation")
        command = payload["command"]
        if not isinstance(command, dict) or not actor or not reason:
            raise ValueError("actor and reason required")
        ids = list(dict.fromkeys([command.get("findingId")] + [command.get(k) for k in ("keep", "drop")] +
                                 [p.get("findingId") for p in command.get("parts", [])]))
        ids = [i for i in ids if i]
        if not ids or any(not isinstance(i, str) or len(i) > 100 for i in ids):
            raise ValueError("finding identity required")
        db.execute("BEGIN IMMEDIATE")
        try:
            records, revisions = {}, {}
            for fid in ids:
                row = db.execute("SELECT revision,body FROM findings WHERE binding=? AND id=?", (binding, fid)).fetchone()
                revisions[fid] = row[0] if row else 0
                if row:
                    records[fid] = json.loads(row[1])
            if command.get("expectedRevisions") != revisions:
                raise ValueError("finding revision changed")
            context = command.get("context") or {}
            if set(context) - {"mode", "instance", "resource", "observation"}:
                raise ValueError("invalid finding context")
            scoped = dict(scopeId=scope["coverageScopeId"], snapshotId=scope["snapshotId"], profileId=scope["profileId"],
                          projectId=scope.get("projectId"), **context)
            obj = restore(scoped, records)
            op = command.get("action")
            if actor.lower() == "ai" or actor.lower().startswith("ai:"):
                if op != "ingest":
                    raise ValueError("AI may only submit candidates")
            if op == "ingest":
                src = upstream(root, binding, command["source"])
                if source_changed(root, binding, dict(source=src)):
                    raise ValueError("current detector version required")
                evidence = bound_evidence(root, scope, command.get("evidence", []))
                if not evidence or set(evidence) - set(src["evidenceRefs"]):
                    raise ValueError("quotes must match detector source evidence")
                candidate = dict(command["candidate"], scope=scoped, scopeId=scope["coverageScopeId"], findingId=command["findingId"],
                                 evidenceRefs=sorted(evidence), originRefs=[src["digest"]], version=VERSION)
                if not isinstance(candidate.get("causeCandidates"), list) or not candidate["causeCandidates"] or \
                        not isinstance(candidate.get("symptom"), str) or not candidate.get("target"):
                    raise ValueError("symptom, target and cause candidates required")
                # Source identity and quote provenance remain inspectable.
                errors = obj.ingest(candidate, src["kind"])
                if errors:
                    raise ValueError(str(errors))
                f = obj.findings[candidate["findingId"]]
                f.update(source=src, evidence=evidence)
            elif op == "rebase":
                fid = command["findingId"]
                old_binding = command.get("priorBinding")
                prior = db.execute("SELECT f.body FROM findings f JOIN bindings b ON b.binding=f.binding "
                    "WHERE f.binding=? AND f.id=? AND b.scope=? AND b.profile=?",
                    (old_binding, fid, scope["coverageScopeId"], scope["profileId"])).fetchone()
                if not prior or fid in records or old_binding == binding:
                    raise ValueError("prior finding unavailable or current finding exists")
                old = json.loads(prior[0])
                src = upstream(root, binding, command["source"])
                if source_changed(root, binding, dict(source=src)):
                    raise ValueError("current detector version required")
                ev = bound_evidence(root, scope, command.get("evidence", []))
                if not ev or set(ev) - set(src["evidenceRefs"]):
                    raise ValueError("current source evidence required")
                candidate = {k: old[k] for k in ("symptom", "causeCandidates", "target", "condition", "searchManifestRef")}
                candidate.update(findingId=fid, scope=scoped, scopeId=scope["coverageScopeId"], evidenceRefs=sorted(ev),
                                 originRefs=[src["digest"]], version=VERSION)
                errors = obj.ingest(candidate, src["kind"])
                if errors:
                    raise ValueError(str(errors))
                f = obj.findings[fid]
                f.update(source=src, evidence=ev, status="STALE", authors=[actor],
                         staleBasis=dict(priorBinding=old_binding, previousStatus=old["status"]))
            elif op == "mark-stale":
                fid = command["findingId"]
                if not source_changed(root, binding, obj.findings[fid]):
                    raise ValueError("no changed source detected")
                f = obj.findings[fid]
                if f["status"] == "CANDIDATE":
                    f.update(status="STALE", staleBasis=dict(changed=["graph"], previousStatus="CANDIDATE"))
                else:
                    obj.mark_changed(["graph"], {fid})
            elif op == "refresh":
                fid = command["findingId"]
                f = obj.findings[fid]
                if f["status"] != "STALE":
                    raise ValueError("stale finding required")
                src = upstream(root, binding, command["source"])
                if source_changed(root, binding, dict(source=src)):
                    raise ValueError("current detector version required")
                ev = bound_evidence(root, scope, command.get("evidence", []))
                if not ev or set(ev) - set(src["evidenceRefs"]):
                    raise ValueError("current source evidence required")
                f.setdefault("previousBases", []).append(dict(source=f["source"], evidence=f["evidence"],
                    sourceBases=f.get("sourceBases", []), review=f.get("independentReview"), fixReview=f.get("fixReview")))
                f.update(source=src, evidence=ev, evidenceRefs=sorted(ev), originRefs=[src["digest"]],
                         sourceBases=[], rootCause=None, resolution=None, independentReview=None, fixReview=None, fix={})
                obj.reopen(fid, actor)
            elif op == "transition":
                fid = command["findingId"]
                if source_changed(root, binding, obj.findings[fid]):
                    raise ValueError("source changed; mark stale and refresh first")
                info = dict(command.get("info") or {})
                # Authority and independent review are derived from recorded human actions.
                if command["to"] in ("CONFIRMED", "REFUTED", "CLOSED"):
                    f = obj.findings[fid]
                    review = f.get("independentReview")
                    if not review or review["actor"] == actor:
                        raise ValueError("independent reviewer required")
                    if command["to"] == "CONFIRMED" and review["verdict"] != "CONFIRM":
                        raise ValueError("confirming counterreview required")
                    if command["to"] == "REFUTED" and review["verdict"] != "REFUTE":
                        raise ValueError("refuting counterreview required")
                    info["review"] = dict(independent=True, ref=review["digest"])
                    if command["to"] == "CONFIRMED":
                        if info.get("authority") != "designer":
                            raise ValueError("designer confirmation required")
                        info["manifest"] = review.get("manifest")
                        if f["symptom"].startswith("UNDEFINED") and (not info["manifest"] or
                                info["manifest"].get("truncated") or review.get("unknownAxes")):
                            raise ValueError("complete search and counterreview required")
                        if info.get("rootCause") == "GAP-009" and (len(set(f["evidenceRefs"]) |
                                set(review.get("evidenceRefs", []))) < 2 or review.get("unknownAxes")):
                            raise ValueError("two-sided evidence and scope review required")
                    if command["to"] == "REFUTED":
                        info["refutationEvidence"] = review["evidenceRefs"]
                    if command["to"] == "CLOSED":
                        fix_review = f.get("fixReview")
                        if not fix_review or fix_review["actor"] == actor or info.get("residualChecked") is not True:
                            raise ValueError("independent fix review and residual check required")
                        info["review"] = fix_review["digest"]
                if command["to"] == "FIX_VERIFIED":
                    regression = upstream(root, binding, info.get("regressionSource") or {})
                    fix_evidence = bound_evidence(root, scope, info.get("fixEvidence", []))
                    if not fix_evidence or not info.get("impactReassessed"):
                        raise ValueError("fix artifact and impact reassessment required")
                    info["artifact"] = sorted(fix_evidence)
                    info["regression"] = regression["digest"]
                    f["fixVerification"] = dict(actor=actor, evidence=fix_evidence, regression=regression)
                obj.transition(fid, command["to"], actor, **info)
            elif op == "fix-review":
                f = obj.findings[command["findingId"]]
                if f["status"] != "FIX_VERIFIED" or actor == (f.get("fixVerification") or {}).get("actor"):
                    raise ValueError("independent fix review required")
                ev = bound_evidence(root, scope, command.get("evidence", []))
                if not ev or not command.get("residualAssessment"):
                    raise ValueError("fix review evidence and residual assessment required")
                f["fixReview"] = dict(actor=actor, evidence=ev, residualAssessment=command["residualAssessment"],
                                      digest=planner.digest([binding, command, actor, reason]))
            elif op == "review":
                f = obj.findings[command["findingId"]]
                if f["status"] != "REVIEW_PENDING" or actor in f.get("authors", []):
                    raise ValueError("independent pending review required")
                refs = command.get("evidenceRefs") or []
                counter = bound_evidence(root, scope, command["evidence"]) if command.get("evidence") else {}
                available = set(f["evidenceRefs"]) | set(counter)
                if not refs or any(r not in available for r in refs):
                    raise ValueError("resolved counterevidence references required")
                axes = command.get("axes") or {}
                if command.get("verdict") not in ("CONFIRM", "REFUTE", "UNRESOLVED"):
                    raise ValueError("review verdict required")
                if set(axes) != set(REVIEW_AXES) or any(not isinstance(v, dict) or
                        v.get("state") not in ("CHECKED", "UNKNOWN", "NOT_APPLICABLE") or not v.get("reason")
                        for v in axes.values()):
                    raise ValueError("counterreview axes and reasons required")
                manifest = None
                if command.get("searchRunId"):
                    manifest = search_manifest(root, binding, scope, command["searchRunId"])
                    unresolved = command.get("unresolvedReferenceRefs")
                    if not isinstance(unresolved, list):
                        raise ValueError("unresolved references must be explicitly reviewed")
                    manifest["unresolvedReferenceRefs"] = unresolved
                f["independentReview"] = dict(actor=actor, reason=reason, evidenceRefs=refs,
                                               axes=axes, manifest=manifest, verdict=command["verdict"], evidence=counter,
                                               unknownAxes=[k for k, v in axes.items() if v["state"] == "UNKNOWN"],
                                               digest=planner.digest([binding, command, actor, reason]))
            elif op == "merge":
                obj.merge(command["keep"], command["drop"], actor)
            elif op == "split":
                parts = command.get("parts") or []
                if any(p.get("findingId") in records for p in parts):
                    raise ValueError("split child already exists")
                parent = obj.findings[command["findingId"]]
                for child in obj.split(command["findingId"], parts, actor):
                    obj.findings[child].update(source=parent["source"], evidence=parent["evidence"],
                                               authors=parent.get("authors", []) + [actor])
            elif op == "severity":
                obj.set_severity(command["findingId"], command["severity"], actor)
            else:
                raise ValueError("unknown finding action")
            token = planner.digest([binding, command, actor, reason, obj.findings])
            if operation == "finding-preview":
                db.rollback()
                return dict(previewDigest=token, changed=list(obj.findings))
            if payload.get("previewDigest") != token:
                raise ValueError("finding preview changed")
            for fid, f in obj.findings.items():
                if op == "ingest":
                    f.setdefault("authors", [actor])
                revision = revisions.get(fid, 0) + 1
                event = dict(command=command, actor=actor, reason=reason, revision=revision,
                             stateDigest=planner.digest(f))
                previous = db.execute("SELECT chain FROM events WHERE binding=? AND id=? ORDER BY revision DESC LIMIT 1",
                                      (binding, fid)).fetchone()
                chain = planner.digest([previous[0] if previous else None, event])
                db.execute("INSERT OR REPLACE INTO findings VALUES (?,?,?,?,?,?,?,?)",
                           (binding, fid, revision, json.dumps(f), ledger.duplicate_key(f), f["status"],
                            f["severity"], int(f["supersededBy"] is None)))
                db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (binding, fid, revision, json.dumps(event), chain))
            db.commit()
            return dict(saved=True, ids=list(obj.findings))
        except BaseException:
            db.rollback()
            raise
    finally:
        db.close()
