"""Local authoritative expected-set adapters for SEC-025. No AI counts are accepted."""
import json
from functools import lru_cache

import ai_task_planner as planner
from planner_workbench import readonly
from security_confidentiality import check_relative_path

FAMILIES = {
    "COV-001": ("Document", "documents"), "COV-002": ("Physical Unit", "units"),
    "COV-003": ("Source", "sources"), "COV-004": ("Perspective", "perspectives"),
    "COV-005": ("Extraction", "sources"), "COV-006": ("Source Mapping", "sources"),
    "COV-007": ("Evidence", "atomic"), "COV-008": ("Negative Decision", "sources"),
    "COV-009": ("Independent Pass", "passes"), "COV-010": ("Difference Review", "passes"),
    "COV-011": ("Omission Review", "sources"), "COV-012": ("Reference", "graph"),
    "COV-013": ("Semantic Graph", "graph"), "COV-014": ("Condition", "combination"),
    "COV-015": ("Combination", "combination"), "COV-016": ("Boundary", "combination"),
    "COV-017": ("Sequence", "sequence"), "COV-018": ("State Transition", "sequence"),
    "COV-019": ("Formal Check", "formal"), "COV-020": ("Finding Resolution", "findings"),
    "COV-021": ("RTL Mapping", "graph"), "COV-022": ("Verification", "graph"),
    "COV-023": ("Checker", "checker"), "COV-024": ("Execution", "execution"),
}
AXES = ("PROCESSED", "DEFINED", "APPROVED", "REACHABLE", "PASS", "DECIDED", "EXECUTED")


def member(identity, *, processed=False, defined=False, approved=False, reachable=False, passed=False,
           excluded=False, decided=False, executed=False, groups=(), refs=(), states=None):
    return dict(id=str(identity), processed=bool(processed), defined=bool(defined), approved=bool(approved),
                reachable=bool(reachable), passed=bool(passed), excluded=bool(excluded),
                decided=bool(decided), executed=bool(executed),
                groups=list(groups), refs=list(refs), states=states or dict(
                    processing="COMPLETE" if processed else "UNKNOWN",
                    semantic="DEFINED" if defined else "UNKNOWN",
                    review="APPROVED" if approved else "PENDING",
                    reachability="REACHABLE" if reachable else "UNTESTED",
                    execution="PASS" if passed else "NOT_RUN"))


def open_store(root, name):
    path = check_relative_path(root, ".sael/coverage/" + name)
    if not path.exists():
        raise ValueError("upstream store unavailable")
    return readonly(path)


@lru_cache(maxsize=2)
def graph_version(root, binding, version, digest):
    from semantic_graph_workbench import load_version
    db = open_store(root, "semantic-graph.sqlite3")
    try:
        graph, actual = load_version(db, binding, version)
        if actual != digest:
            raise ValueError("graph revision changed")
        return graph
    finally:
        db.close()


def describe(root, scope, binding, family, selection):
    """Return a revision-pinned source description and a resumable range reader."""
    if family not in FAMILIES or not isinstance(selection, dict):
        raise ValueError("invalid metric family or source")
    kind = FAMILIES[family][1]
    if family == "COV-011":
        return dict(token=planner.digest([binding, family]), state="UNKNOWN", total=None,
                    blockers=["OMISSION_REVIEW_OBLIGATIONS_REQUIRED"]), lambda start, limit: []
    if scope.get("denominatorState") == "UNKNOWN" and kind in ("documents", "units", "sources", "perspectives"):
        return dict(token=planner.digest([binding, family, scope.get("storeVersion")]), state="UNKNOWN", total=None,
                    blockers=["UPSTREAM_DENOMINATOR_UNKNOWN"]), lambda start, limit: []
    if kind in ("documents", "units", "sources"):
        seq = scope[kind if kind != "sources" else "entries"]
        if kind == "sources":
            import source_coverage_ledger as ledger
            effective = ledger.current_view(scope)["rows"]
            by_id = {e["entryId"]: e for e in seq}
            seq = [dict(by_id[r["entryId"]], processingState=r["state"], disposition=r["disposition"],
                        reviewState=r["review"], requirementRefs=r["requirementRefs"]) for r in effective]
        token = planner.digest([binding, scope.get("storeVersion"), scope.get("generation"), kind, seq])
        state = "PROVISIONAL" if scope.get("denominatorState") != "FIXED" or scope.get("denominatorIssues") or any(
            u.get("decomposition") != "COMPLETE" for u in scope["units"]) else "FIXED"
        def read(start, limit):
            out = []
            for x in seq[start:start+limit]:
                if kind == "documents":
                    out.append(member(x["sourceId"], processed=x.get("registration") == "REGISTERED",
                                      groups=[x["sourceId"]], refs=[x["sourceId"]]))
                elif kind == "units":
                    out.append(member(x["unitRef"], processed=x.get("decomposition") == "COMPLETE",
                                      groups=[x["sourceId"]], refs=[x["unitRef"]]))
                else:
                    complete = x.get("processingState") == "COMPLETE" and bool(x.get("resultInputDigest")) \
                        and x.get("resultInputDigest") == x.get("inputDigest") and (
                            not x.get("contextDigest") or x.get("resultContextDigest") == x.get("contextDigest"))
                    reviewed = complete and x.get("reviewState") == "APPROVED"
                    if family == "COV-008" and x.get("disposition") not in ("NO_REQUIREMENT", "NOT_APPLICABLE"):
                        # Negative decisions have their own expected set, sourced from recorded decisions.
                        continue
                    mapped = bool(x.get("requirementRefs")) or (reviewed and x.get("disposition") == "NO_REQUIREMENT")
                    out.append(member(x["entryId"], processed=complete, defined=mapped, approved=reviewed,
                                      excluded=reviewed and x.get("disposition") == "NOT_APPLICABLE" and bool(x.get("reason")),
                                      groups=[x["sourceId"], x["unitRef"]], refs=[x.get("occurrenceId") or x["entryId"]],
                                      states=dict(processing=x.get("processingState", "PENDING"),
                                          semantic=x.get("disposition", "UNKNOWN"), review=x.get("reviewState", "PENDING"),
                                          reachability="UNTESTED", execution="NOT_RUN")))
            return out
        if family == "COV-008":
            # Freeze the decision inventory before paging.
            seq = [x for x in seq if x.get("disposition") in ("NO_REQUIREMENT", "NOT_APPLICABLE")]
            token = planner.digest([token, seq])
            state = "PROVISIONAL"
        if family == "COV-011":
            state = "PROVISIONAL"
        return dict(token=token, state=state, total=len(seq), blockers=list(scope.get("denominatorIssues") or [])), read
    if kind == "perspectives":
        return perspective_source(root, scope, binding, selection)
    if kind in ("formal", "combination", "sequence", "findings", "graph", "passes", "atomic", "checker", "execution"):
        try:
            return specialized(root, scope, binding, family, kind, selection)
        except ValueError as e:
            if str(e) != "upstream store unavailable":
                raise
            return dict(token=planner.digest([binding, family, selection, "unavailable"]), state="UNKNOWN",
                        total=None, blockers=["UPSTREAM_STORE_UNAVAILABLE"]), lambda start, limit: []
    raise ValueError("unsupported source")


def perspective_source(root, scope, binding, selection):
    """Project the selected, revision-bound perspective obligations and stored attempts."""
    import extraction_perspectives as perspectives
    import source_coverage_ledger as ledger
    if selection.get("library", "CURRENT") not in ("CURRENT", "COMMON"):
        raise ValueError("invalid perspective library")
    library = perspectives.common_library()
    key = (scope["coverageScopeId"], scope["generation"])
    db = None
    try:
        db = open_store(root, "perspectives.sqlite3")
        selected = db.execute("SELECT digest,body FROM selections JOIN libraries USING(scope,generation,digest) "
                              "WHERE scope=? AND generation=?", key).fetchone()
    except ValueError as e:
        if str(e) != "upstream store unavailable":
            raise
        selected = None
    try:
        if selected and selection.get("library", "CURRENT") != "COMMON":
            library = json.loads(selected[1])
            perspectives.validate_library(library)
            if perspectives.library_digest(library) != selected[0]:
                raise ValueError("perspective library digest mismatch")
        digest = perspectives.library_digest(library)
        ps = perspectives.active_perspectives(library)
        entries = [r for r in ledger.current_view(scope)["rows"]]
        by_id = {e["entryId"]: e for e in scope["entries"]}
        entries = [dict(r, occurrenceId=by_id[r["entryId"]].get("occurrenceId")) for r in entries]
        version = (0, None)
        if db:
            version = db.execute("SELECT COUNT(*),MAX(rowid) FROM results WHERE scope=? AND generation=? AND library=?",
                                 (*key, digest)).fetchone()
        token = planner.digest([binding, scope.get("storeVersion"), entries, digest, version])
        state = "FIXED" if ledger.aggregate(scope)["scope"]["denominatorState"] == "FIXED" else "PROVISIONAL"
        def read(start, limit):
            connection = None
            try:
                if db is not None:
                    connection = open_store(root, "perspectives.sqlite3")
                    connection.execute("BEGIN")
                    current_version = connection.execute(
                        "SELECT COUNT(*),MAX(rowid) FROM results WHERE scope=? AND generation=? AND library=?",
                        (*key, digest)).fetchone()
                    if current_version != version:
                        raise ValueError("perspective results changed; rebuild snapshot")
                results = {}
                if connection and ps and start < len(entries) * len(ps) and limit:
                    first = start // len(ps)
                    last = min(len(entries), (start + limit - 1) // len(ps) + 1)
                    ids = [e["occurrenceId"] for e in entries[first:last] if e["occurrenceId"]]
                    for pos in range(0, len(ids), 400):
                        batch = ids[pos:pos+400]
                        marks = ",".join("?" for _ in batch)
                        query = f"""SELECT r.occurrence,r.perspective,r.revision,r.body FROM results r JOIN
                            (SELECT occurrence,perspective,revision,MAX(attempt) AS attempt FROM results
                             WHERE scope=? AND generation=? AND library=? AND occurrence IN ({marks})
                             GROUP BY occurrence,perspective,revision) latest
                            USING(occurrence,perspective,revision,attempt)
                            WHERE r.scope=? AND r.generation=? AND r.library=?"""
                        for occurrence, pid, revision, body in connection.execute(query, (*key, digest, *batch, *key, digest)):
                            results[(occurrence, pid, revision)] = json.loads(body)
                out = []
                for i in range(start, min(start + limit, len(entries) * len(ps))):
                    e, p = entries[i // len(ps)], ps[i % len(ps)]
                    result = results.get((e["occurrenceId"], p["perspectiveId"], p["revision"]), {})
                    complete = result.get("processingState") == "COMPLETE" and not result.get("truncated")
                    approved = complete and result.get("reviewState") == "APPROVED"
                    disposition = result.get("disposition", "UNKNOWN")
                    out.append(member(planner.digest([e["entryId"], p["perspectiveId"], p["revision"]]),
                        processed=complete, approved=approved,
                        defined=complete and (disposition == "EXTRACTED" or approved and disposition == "NO_REQUIREMENT"),
                        excluded=approved and disposition == "NOT_APPLICABLE" and bool(result.get("reason")),
                        groups=[e["sourceId"], e["unitRef"], p["perspectiveId"]],
                        refs=[e["entryId"], p["perspectiveId"]],
                        states=dict(processing="COMPLETE" if complete else "PENDING", semantic=disposition,
                                    review=result.get("reviewState", "PENDING"), reachability="UNTESTED", execution="NOT_RUN")))
                return out
            finally:
                if connection:
                    connection.close()
        return dict(token=token, state=state, total=len(entries)*len(ps),
                    blockers=list(scope.get("denominatorIssues") or [])), read
    finally:
        if db:
            db.close()


def specialized(root, scope, binding, family, kind, selection):
    def unknown(reason):
        return dict(token=planner.digest([binding, family, selection, reason]), state="UNKNOWN", total=None,
                    blockers=[reason]), lambda start, limit: []
    if kind in ("passes", "atomic") and family in ("COV-007", "COV-009", "COV-010"):
        return shard_source(root, scope, binding, family, selection)
    if kind in ("passes", "atomic", "checker", "execution"):
        return unknown("AUTHORITATIVE_" + kind.upper() + "_BINDING_REQUIRED")
    if kind == "formal":
        db = open_store(root, "formal.sqlite3")
        try:
            dg = selection.get("modelDigest")
            row = db.execute("SELECT body FROM models WHERE binding=? AND digest=?", (binding, dg)).fetchone()
            if not row:
                return unknown("FORMAL_MODEL_UNAVAILABLE")
            spec = json.loads(row[0])
            count = db.execute("SELECT COUNT(*) FROM results WHERE binding=? AND model=?", (binding, dg)).fetchone()[0]
            retries = db.execute("SELECT COUNT(*) FROM attempts WHERE binding=? AND model=?", (binding, dg)).fetchone()[0]
            approved = bool(db.execute("SELECT 1 FROM approvals WHERE binding=? AND digest=?", (binding, dg)).fetchone())
        finally:
            db.close()
        def read(start, limit):
            db = open_store(root, "formal.sqlite3")
            try:
                rows = dict(db.execute("SELECT ordinal,body FROM results WHERE binding=? AND model=? AND ordinal>=? AND ordinal<?",
                                       (binding, dg, start, start+limit)))
                out = []
                for i, o in enumerate(spec["obligations"][start:start+limit], start):
                    r = json.loads(rows[i]) if i in rows else {}
                    out.append(member(o["id"], processed=r.get("result") in ("SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "ERROR"),
                        decided=r.get("result") in ("SAT", "UNSAT"),
                        executed=r.get("result") in ("SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "ERROR"), approved=approved,
                        reachable=r.get("interpretation") == "MODEL_SATISFIABLE" and r.get("result") == "SAT",
                        groups=[o["kind"]], refs=o["evidenceRefs"], states=dict(
                            processing="COMPLETE" if r else "PENDING", semantic="UNKNOWN", solverResult=r.get("result", "NOT_RUN"),
                            review="APPROVED" if approved else "PENDING", reachability="REACHABLE" if
                            r.get("interpretation") == "MODEL_SATISFIABLE" and r.get("result") == "SAT" else "UNTESTED",
                            execution="NOT_RUN")))
                return out
            finally:
                db.close()
        return dict(token=planner.digest([binding, dg, count, retries, approved]), state="FIXED",
                    total=len(spec["obligations"]), blockers=["DECLARED_MODEL_SCOPE_ONLY"]), read
    if kind == "findings":
        db = open_store(root, "findings.sqlite3")
        try:
            version = db.execute("SELECT COUNT(*),MAX(rowid) FROM events WHERE binding=?", (binding,)).fetchone()
            total = db.execute("SELECT COUNT(*) FROM findings WHERE binding=? AND active=1 AND status IN "
                "('CONFIRMED','FIX_PLANNED','FIX_IN_PROGRESS','FIX_VERIFIED','CLOSED')", (binding,)).fetchone()[0]
        finally:
            db.close()
        def read(start, limit):
            db = open_store(root, "findings.sqlite3")
            try:
                rows = db.execute("SELECT id,body FROM findings WHERE binding=? AND active=1 AND status IN "
                    "('CONFIRMED','FIX_PLANNED','FIX_IN_PROGRESS','FIX_VERIFIED','CLOSED') ORDER BY id LIMIT ? OFFSET ?",
                    (binding, limit, start))
                out = []
                for fid, body in rows:
                    f = json.loads(body)
                    out.append(member(fid, processed=f["status"] in ("FIX_VERIFIED", "CLOSED"),
                        approved=f["status"] == "CLOSED", groups=[f.get("target") or "UNKNOWN_GROUP"],
                        refs=f.get("evidenceRefs", [])))
                return out
            finally:
                db.close()
        return dict(token=planner.digest([binding, version]), state="PROVISIONAL", total=total,
                    blockers=["CONFIRMED_FINDINGS_ONLY"]), read
    if kind in ("combination", "sequence"):
        filename = "combinations.sqlite3" if kind == "combination" else "sequences.sqlite3"
        db = open_store(root, filename)
        try:
            if kind == "combination":
                run = selection.get("runId")
                row = db.execute("SELECT spec,cursor,total,status FROM runs WHERE binding=? AND id=?", (binding, run)).fetchone()
                if not row:
                    return unknown("COMBINATION_RUN_UNAVAILABLE")
                dg, cursor, total, status = row
                spec = json.loads(db.execute("SELECT body FROM specs WHERE binding=? AND digest=?", (binding, dg)).fetchone()[0])
                mode = spec["generationPolicy"]["mode"]
                if family == "COV-016" and mode != "BOUNDARY":
                    return unknown("BOUNDARY_POLICY_REQUIRED")
                if family == "COV-014" and mode not in ("CONDITION_PARTITION", "SYMBOLIC"):
                    return unknown("CONDITION_REGION_POLICY_REQUIRED")
                total = int(total) if total is not None else None
                targets = spec["targets"]
                size = len(targets)
                total = None if total is None else total*size
                token = planner.digest([binding, run, cursor, status, dg])
            else:
                run = selection.get("runId")
                row = db.execute("SELECT cursor,total FROM runs WHERE binding=? AND id=?", (binding, run)).fetchone()
                if not row:
                    return unknown("SEQUENCE_RUN_UNAVAILABLE")
                cursor, total = row
                total = int(total) if total is not None else None
                if family == "COV-018":
                    dimension = selection.get("dimension")
                    if dimension not in ("state", "transition", "transitionPair"):
                        return unknown("STATE_TRANSITION_EXPECTATION_REQUIRED")
                    from sequence_workbench import GENERATOR
                    dg = selection.get("specDigest")
                    model = db.execute("SELECT body FROM specs WHERE binding=? AND digest=?", (binding, dg)).fetchone()
                    if not model or run != planner.digest([binding, dg, GENERATOR]):
                        return unknown("DECLARED_STATE_TRANSITION_SET_REQUIRED")
                    policy = json.loads(model[0])["policy"]
                    if policy.get("mode") not in ("STATE_PATH", "TRANSITION_PAIR"):
                        return unknown("STATE_PATH_POLICY_REQUIRED")
                    transitions = policy.get("transitions", [])
                    if dimension == "state":
                        expected = list(policy.get("states", []))
                    elif dimension == "transition":
                        expected = [t["id"] for t in transitions]
                    else:
                        expected = [planner.canonical([a["id"], b["id"]]) for a in transitions for b in transitions
                                    if a["to"] == b["from"]]
                    expected = sorted(set(expected))
                    observed = {r[0] for r in db.execute("SELECT id FROM coverage_items WHERE binding=? AND run=? AND kind=?",
                                                        (binding, run, dimension))}
                    token = planner.digest([binding, run, cursor, dg, dimension])
                    return dict(token=token, state="PROVISIONAL", total=len(expected),
                        blockers=["DECLARED_TRANSITIONS_ONLY", "FINITE_PATH_POLICY"]), lambda start, limit: [
                            member(k, processed=k in observed, groups=[dimension], refs=[run])
                            for k in expected[start:start+limit]]
                token = planner.digest([binding, run, cursor, total])
        finally:
            db.close()
        if total is None:
            return unknown("SYMBOLIC_OR_UNBOUNDED_DENOMINATOR")
        def read(start, limit):
            db = open_store(root, filename)
            try:
                out = []
                for i in range(start, min(start+limit, total)):
                    if kind == "combination":
                        ordinal, target_index = divmod(i, size)
                        row = db.execute("SELECT body FROM outputs WHERE binding=? AND run=? AND ordinal=? AND targetIndex=?",
                                         (binding, run, str(ordinal), target_index)).fetchone()
                        result = json.loads(row[0]) if row else {}
                        state = result.get("definitionState")
                        out.append(member(planner.digest([run, ordinal, targets[target_index]]),
                            processed=state in ("DEFINED", "PARTIALLY_DEFINED", "UNDEFINED_CANDIDATE", "CONFLICT_CANDIDATE", "OVERLAP_CANDIDATE"),
                            defined=state == "DEFINED", groups=[targets[target_index], mode], refs=[run, str(ordinal)]))
                    else:
                        row = db.execute("SELECT body FROM rows WHERE binding=? AND run=? AND ordinal=?", (binding, run, str(i))).fetchone()
                        result = json.loads(row[0]) if row else {}
                        obs = result.get("observations", [])
                        out.append(member(planner.digest([run, i]), processed=bool(obs) and all(o["definitionState"] != "UNKNOWN" for o in obs),
                            defined=bool(obs) and all(o["definitionState"] == "DEFINED" for o in obs),
                            groups=["bounded-sequence"], refs=[run, str(i)]))
                return out
            finally:
                db.close()
        blockers = ["POLICY_BOUNDED"]
        if kind == "combination" and mode == "SYMBOLIC":
            blockers.append("SYMBOLIC_REGION_MEASURE_UNDEFINED")
        return dict(token=token, state="PROVISIONAL" if family in ("COV-014", "COV-017") else "FIXED",
                    total=total, blockers=blockers), read
    if kind == "graph":
        if family == "COV-012":
            db = open_store(root, "references.sqlite3")
            try:
                row = db.execute("SELECT digest,body FROM publications WHERE scope=? AND snapshot=? AND profile=?",
                    (scope["coverageScopeId"], scope["snapshotId"], scope["profileId"])).fetchone()
                if not row:
                    return unknown("REFERENCE_PUBLICATION_REQUIRED")
                dg, body = row
                publication = json.loads(body)
                if publication.get("scopeBinding") != binding or planner.digest(publication) != dg:
                    return unknown("REFERENCE_PUBLICATION_STALE")
                items = publication["edges"]
            finally:
                db.close()
            return dict(token=planner.digest([binding, dg]), state="PROVISIONAL", total=len(items),
                blockers=["REFERENCE_DISCOVERY_INCOMPLETE"]), lambda start, limit: [
                    member(e["referenceId"], processed=e.get("resolutionState") == "RESOLVED",
                           approved=e.get("reviewState") == "APPROVED" and e.get("resolutionState") == "RESOLVED",
                           groups=[e["sourceOccurrenceId"]], refs=e.get("evidenceRefs", []))
                    for e in items[start:start+limit]]
        db = open_store(root, "semantic-graph.sqlite3")
        try:
            version = selection.get("version")
            if type(version) is not int or version < 1:
                return unknown("GRAPH_VERSION_REQUIRED")
            row = db.execute("SELECT digest FROM versions WHERE binding=? AND version=?", (binding, version)).fetchone()
            if not row:
                return unknown("GRAPH_VERSION_UNAVAILABLE")
            dg = row[0]
            current = graph_version(str(root), binding, version, dg)
        finally:
            db.close()
        graph = current["graph"]
        edge_kind = {"COV-012": "ALIAS_OF", "COV-021": "IMPLEMENTED_BY", "COV-022": "VERIFIED_BY"}.get(family)
        edges = {}
        nodes = list(graph["nodes"].values())
        node_kinds = {n["nodeId"]: n["kind"] for n in nodes}
        target_kind = {"COV-021": "RTL", "COV-022": "Verification"}.get(family)
        for edge in graph["edges"]:
            if edge.get("kind") == edge_kind and (not target_kind or node_kinds.get(edge["toNodeId"]) == target_kind):
                edges.setdefault(edge["fromNodeId"], []).append(edge)
        if family == "COV-013":
            items = list(graph["edges"])
            def convert(e):
                return member(e["edgeId"], processed=e["reviewState"] == "CONFIRMED",
                    approved=e["reviewState"] == "CONFIRMED", groups=[e["kind"]], refs=e["evidenceRefs"])
        else:
            items = [n for n in nodes if n["kind"] == ("Requirement" if family != "COV-012" else "Source")]
            def convert(n):
                links = [e for e in edges.get(n["nodeId"], []) if e.get("reviewState") == "CONFIRMED" and not e.get("sourceStale")]
                return member(n["nodeId"], processed=bool(links), approved=bool(links),
                              groups=[n["scopeId"]], refs=[e["edgeId"] for e in links])
        return dict(token=planner.digest([binding, version, dg, family]), state="PROVISIONAL", total=len(items),
                    blockers=["KNOWN_GRAPH_ONLY"]), lambda start, limit: [convert(x) for x in items[start:start+limit]]
    return unknown("SOURCE_ADAPTER_UNAVAILABLE")


def shard_source(root, scope, binding, family, selection):
    """Known field/pass obligations from a bound plan shard, never link counts."""
    import run_workbench as run
    task_id = selection.get("taskId")
    if not isinstance(task_id, str) or not task_id:
        return dict(token=planner.digest([binding, family, "missing-shard"]), state="UNKNOWN", total=None,
                    blockers=["PLAN_SHARD_REQUIRED"]), lambda start, limit: []
    dg, shard = run.load(root, scope["snapshotId"], scope["profileId"], task_id)
    if shard["plan"]["scopeId"] != scope["coverageScopeId"]:
        raise ValueError("plan scope mismatch")
    path = check_relative_path(root, ".sael/coverage/runs/" + dg + ".sqlite3")
    if not path.exists():
        return dict(token=planner.digest([binding, dg, "no-run"]), state="UNKNOWN", total=None,
                    blockers=["RUN_LEDGER_UNAVAILABLE"]), lambda start, limit: []
    db = readonly(path)
    try:
        count = db.execute("SELECT COUNT(*) FROM results").fetchone()[0]
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        ev_version = db.execute("SELECT v FROM meta WHERE k='version'").fetchone()[0] if "evidence_link" in tables else 0
        pass_version = db.execute("SELECT COUNT(*),MAX(seq) FROM pass_events").fetchone() if "pass_events" in tables else (0, None)
        return_rows = list(db.execute("SELECT task_id,key,payload,attempt_id FROM results ORDER BY task_id,key"))
        isolated = {}
        if "pass_attempts" in tables:
            for attempt, body in db.execute("SELECT attempt,body FROM pass_attempts"):
                iso = json.loads(body).get("isolation") or {}
                isolated[attempt] = bool(iso.get("blindInput") and iso.get("sessionIsolation") in ("VERIFIED", "ENFORCED"))
        links = {}
        if "evidence_link" in tables:
            for rid, field, loc, quote, review, body in db.execute(
                    "SELECT requirement_id,field_path,location_status,quote_status,review_status,body FROM evidence_link"):
                b = json.loads(body)
                if loc == "VERIFIED" and quote == "EXACT" and b.get("role") != "CONTEXT":
                    key = (rid, field)
                    links[key] = links.get(key, False) or (review == "APPROVED" and b.get("semanticStatus") == "SUPPORTED")
    finally:
        db.close()
    if family == "COV-007":
        items = []
        for task, key, payload, attempt in return_rows:
            record = json.loads(payload).get("outputRecord") or {}
            for draft in record.get("requirements", []):
                rid = "DRAFT-" + planner.digest([task, key, draft["localDraftId"]])[:24]
                for field in ("statement", "condition", "effect", "unformalized", "timing", "relatedObligations"):
                    if field != "statement" and field not in draft:
                        continue
                    pair = (rid, "/" + field)
                    items.append(member(planner.digest(pair), processed=pair in links, defined=links.get(pair, False),
                                        approved=links.get(pair, False), groups=[rid], refs=list(pair)))
    elif family == "COV-010":
        assigned = {}
        for task in shard["plan"]["tasks"]:
            if task["status"] == "SUPERSEDED":
                continue
            for entry in task["primary"]:
                assigned[(task["taskId"], run.key(entry))] = (entry["occurrenceId"], entry["perspectiveId"], task["passId"])
        comparisons = {}
        for task, key, payload, attempt in return_rows:
            if not isolated.get(attempt) or (task, key) not in assigned:
                continue
            occurrence, perspective, pass_id = assigned[(task, key)]
            record = json.loads(payload).get("outputRecord") or {}
            comparisons.setdefault((occurrence, perspective), {})[pass_id] = record.get("disposition")
        items = []
        for key, passes in comparisons.items():
            if len(passes) >= 2 and len(set(passes.values())) > 1:
                items.append(member(planner.digest(key), groups=[key[1]], refs=[key[0]]))
        if not comparisons or not any(len(p) >= 2 for p in comparisons.values()):
            return dict(token=planner.digest([binding, dg, count, pass_version, "no-comparison"]),
                        state="UNKNOWN", total=None, blockers=["INDEPENDENT_PASS_COMPARISON_REQUIRED"]), lambda a, b: []
    else:
        assigned = {}
        for task in shard["plan"]["tasks"]:
            if task["status"] == "SUPERSEDED":
                continue
            for entry in task["primary"]:
                assigned[(task["passId"], entry["occurrenceId"], entry["perspectiveId"])] = (task["taskId"], run.key(entry))
        accepted = {(t, k) for t, k, _, attempt in return_rows if isolated.get(attempt)}
        items = []
        for entry in shard["plan"]["expected"]:
            for p in shard["plan"]["passes"]:
                key = (p["passId"], entry["occurrenceId"], entry["perspectiveId"])
                items.append(member(planner.digest(key), processed=assigned.get(key) in accepted,
                                    groups=[p["passId"], entry["perspectiveId"]], refs=[entry["occurrenceId"]]))
    token = planner.digest([binding, dg, count, ev_version, pass_version, sorted(isolated.items())])
    return dict(token=token, state="PROVISIONAL", total=len(items),
                blockers=["SHARD_ONLY", "EXTERNAL_SESSION_ISOLATION_NOT_ASSUMED"]), lambda start, limit: items[start:start+limit]
