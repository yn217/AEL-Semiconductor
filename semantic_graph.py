"""Typed semantic graph and cross-spec exploration obligations (SEC-020, candidate contract; no schema/API link).

Nodes are keyed by scope + hierarchy path + kind + name, never by name alone. Edges keep direction, condition AST,
timing (None = unspecified, not immediate), origin and evidence. A pattern hit is a review candidate, not a
contradiction. A missing edge is not proof that no relation exists. Search that is cut off keeps its frontier.
"""
NODE_KINDS = ("Module", "Instance", "Interface", "Signal", "Register", "BitField", "Memory", "Resource", "State",
              "Event", "Condition", "Action", "Constraint", "Parameter", "ClockDomain", "ResetDomain", "PowerDomain",
              "Requirement", "Source", "RTL", "Verification", "Evidence")
EDGE_KINDS = ("CONTAINS", "INSTANCE_OF", "DEFINES", "READS", "WRITES", "UPDATES", "HOLDS", "TRIGGERS", "GUARDS",
              "TRANSITIONS_TO", "PRECEDES", "CONCURRENT_WITH", "EXCLUDES", "PRIORITY_OVER", "CONSTRAINS",
              "EXCEPTION_TO", "SHARES_RESOURCE", "CLOCKED_BY", "RESET_BY", "POWERED_BY", "IMPLEMENTED_BY",
              "VERIFIED_BY", "SUPPORTED_BY", "ALIAS_OF", "CANDIDATE_RELATED")
ORIGINS = ("EXPLICIT", "DERIVED", "INFERRED", "EXTERNAL", "ASSUMED")
REVIEW_STATES = ("PROPOSED", "CONFIRMED", "REJECTED", "AMBIGUOUS", "STALE")
PATTERNS = {"PAT-001": "multiple updaters of one resource", "PAT-002": "update/read conflict",
            "PAT-013": "cyclic dependency", "PAT-018": "unresolved alias", "PAT-019": "missing source evidence"}
RESOURCE_KINDS = ("Resource", "Register", "BitField", "Memory", "State", "Signal")
APPLICABLE = {"PAT-001": RESOURCE_KINDS, "PAT-002": RESOURCE_KINDS, "PAT-013": NODE_KINDS,
              "PAT-018": NODE_KINDS, "PAT-019": NODE_KINDS}
UPDATE_EDGES = ("UPDATES", "WRITES")
DEPENDENCY_EDGES = ("READS", "WRITES", "UPDATES", "TRIGGERS", "GUARDS", "PRECEDES", "TRANSITIONS_TO")
CONDITION_OPS = ("AND", "OR", "NOT", "ATOM")
UNKNOWN_FIELDS = ("width", "signed", "clockDomain", "resetDomain", "powerDomain")


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def node_key(n):
    return (n.get("scopeId"), tuple(n.get("path") or ()), n.get("kind"), n.get("name"))


def _check_condition(c):
    """None = unspecified. AND/OR/NOT keep multi-input relations in one AST (AND is never split into ORed edges)."""
    if c is None:
        return True
    if not isinstance(c, dict) or c.get("op") not in CONDITION_OPS:
        return False
    if c["op"] == "ATOM":
        return _text(c.get("ref"))
    args = c.get("args")
    return (isinstance(args, list) and bool(args) and (c["op"] != "NOT" or len(args) == 1)
            and all(a is not None and _check_condition(a) for a in args))


def build(nodes, edges):
    """-> {nodes, edges, errors}. Invalid rows are rejected with a code, not repaired. Same name under a different
    path/scope stays a separate node; an identical key twice is DUPLICATE_KEY, never a silent merge. Unknown
    width/signed/domain stay None and need a reason in unknownReasons."""
    out_n, out_e, errors, keys = {}, [], [], {}
    for n in nodes if isinstance(nodes, (list, tuple)) else ():
        n = n if isinstance(n, dict) else {}
        nid = n.get("id")
        if not _text(nid) or nid in out_n:
            errors.append(dict(id=nid, code="NODE_ID_INVALID_OR_DUPLICATE"))
        elif n.get("kind") not in NODE_KINDS:
            errors.append(dict(id=nid, code="NODE_KIND_UNKNOWN"))
        elif not _text(n.get("name")) or not _text(n.get("scopeId")):
            errors.append(dict(id=nid, code="NODE_IDENTITY_MISSING"))
        elif node_key(n) in keys:
            errors.append(dict(id=nid, code="DUPLICATE_KEY", sameAs=keys[node_key(n)]))
        else:
            reasons = n.get("unknownReasons") or {}
            missing = [f for f in UNKNOWN_FIELDS if n.get(f) is None and not _text(reasons.get(f))]
            if missing:
                errors.append(dict(id=nid, code="UNKNOWN_REASON_MISSING", fields=missing))
                continue
            keys[node_key(n)] = nid
            out_n[nid] = dict(n, path=list(n.get("path") or ()), aliasOf=n.get("aliasOf"))
    seen = set()
    for e in edges if isinstance(edges, (list, tuple)) else ():
        e = e if isinstance(e, dict) else {}
        eid = e.get("edgeId")
        if not _text(eid) or eid in seen:
            errors.append(dict(id=eid, code="EDGE_ID_INVALID_OR_DUPLICATE"))
            continue
        seen.add(eid)
        state = e.get("reviewState", "PROPOSED")
        code = None
        if e.get("kind") not in EDGE_KINDS:
            code = "EDGE_KIND_UNKNOWN"
        elif e.get("fromNodeId") not in out_n or e.get("toNodeId") not in out_n:
            code = "EDGE_ENDPOINT_UNKNOWN"
        elif e.get("origin") not in ORIGINS:
            code = "EDGE_ORIGIN_UNKNOWN"
        elif state not in REVIEW_STATES:
            code = "REVIEW_STATE_UNKNOWN"
        elif not _check_condition(e.get("condition")):
            code = "CONDITION_INVALID"
        elif state == "CONFIRMED" and e["origin"] in ("INFERRED", "ASSUMED"):
            code = "INFERENCE_CANNOT_BE_CONFIRMED_AS_SPEC"
        if code:
            errors.append(dict(id=eid, code=code))
            continue
        out_e.append(dict(e, evidenceRefs=sorted(set(e.get("evidenceRefs") or ())),
                          sourceOccurrenceRefs=sorted(set(e.get("sourceOccurrenceRefs") or ())),
                          timing=e.get("timing"), reviewState=state))
    return dict(nodes=out_n, edges=out_e, errors=errors)


def index(graph):
    """Forward/reverse adjacency so patterns never scan all node pairs."""
    fwd, rev = {}, {}
    for e in graph["edges"]:
        fwd.setdefault(e["fromNodeId"], []).append(e)
        rev.setdefault(e["toNodeId"], []).append(e)
    return dict(fwd=fwd, rev=rev)


def _live(e):
    return e["reviewState"] != "REJECTED"


def obligations(graph, scopes, revision, exclusions=None):
    """Expected set = scope x applicable node x pattern x revision (type-limited, not a full product).
    exclusions: {(nodeId, patternId): reason}. Every non-excluded row starts 'open'."""
    excl = exclusions or {}
    rows = []
    for nid in sorted(graph["nodes"]):
        n = graph["nodes"][nid]
        if n["scopeId"] not in scopes:
            continue
        for pat in sorted(PATTERNS):
            if n["kind"] not in APPLICABLE[pat]:
                continue
            row = dict(id=f"{n['scopeId']}|{nid}|{pat}|{revision}", scopeId=n["scopeId"], nodeId=nid,
                       patternId=pat, revision=revision, status="open")
            if (nid, pat) in excl:
                row.update(status="excluded", reason=excl[(nid, pat)])
            rows.append(row)
    return rows


def _cycles(graph, idx, budget):
    """Iterative Tarjan SCC over dependency edges -> (cycles, cut). A cut run returns nothing it cannot vouch for."""
    adj = {n: [e["toNodeId"] for e in idx["fwd"].get(n, ()) if e["kind"] in DEPENDENCY_EDGES and _live(e)]
           for n in graph["nodes"]}
    order, low, onst, stack, sccs, steps = {}, {}, set(), [], [], 0
    for root in sorted(adj):
        if root in order:
            continue
        work = [(root, 0)]
        while work:
            v, i = work.pop()
            if v not in order:
                order[v] = low[v] = len(order)
                stack.append(v)
                onst.add(v)
            steps += 1
            if steps > budget:
                return [], True
            descended = False
            for j in range(i, len(adj[v])):
                w = adj[v][j]
                if w not in order:
                    work.append((v, j + 1))
                    work.append((w, 0))
                    descended = True
                    break
                if w in onst:
                    low[v] = min(low[v], order[w])
            if descended:
                continue
            if low[v] == order[v]:
                comp = []
                while True:
                    w = stack.pop()
                    onst.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1 or v in adj[v]:
                    sccs.append(sorted(comp))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
    return sccs, False


def run_patterns(graph, obligation_rows, policy):
    """policy: {maxFindings, maxSteps}. -> findings, obligations (returned/open), frontier, truncated, policyDigest.
    A truncated run never reports success: unreturned obligations stay open and are listed in frontier."""
    max_f, max_steps = policy.get("maxFindings", 100), policy.get("maxSteps", 100000)
    idx = index(graph)
    findings, returned, state = [], set(), {"truncated": False}

    def add(pat, node_ids, edges, **kw):
        if len(findings) >= max_f:
            state["truncated"] = True
            return
        findings.append(dict(patternId=pat, nodeIds=node_ids, edgeIds=sorted(e["edgeId"] for e in edges),
                             conditions={e["edgeId"]: e.get("condition") for e in edges},
                             evidenceRefs=sorted({r for e in edges for r in e["evidenceRefs"]}),
                             status="CANDIDATE", **kw))

    for o in obligation_rows:
        if o["status"] != "open" or o["patternId"] == "PAT-013":
            continue
        if state["truncated"]:
            break
        nid, pat = o["nodeId"], o["patternId"]
        into = [e for e in idx["rev"].get(nid, ()) if _live(e)]
        out = [e for e in idx["fwd"].get(nid, ()) if _live(e)]
        before = len(findings)
        if pat == "PAT-001":
            ups = [e for e in into if e["kind"] in UPDATE_EDGES]
            who = sorted({e["fromNodeId"] for e in ups})
            if len(who) > 1:
                add(pat, [nid] + who, ups, resource=nid)
        elif pat == "PAT-002":
            ups = [e for e in into if e["kind"] in UPDATE_EDGES]
            rds = [e for e in into if e["kind"] == "READS"]
            if ups and rds:
                who = sorted({e["fromNodeId"] for e in ups + rds})
                add(pat, [nid] + who, ups + rds, resource=nid)
        elif pat == "PAT-018":
            target = graph["nodes"][nid].get("aliasOf")
            if target and target not in graph["nodes"]:
                add(pat, [nid], [], unresolved=target)
            for e in into:
                if e["kind"] == "ALIAS_OF" and not (e["evidenceRefs"] and _text(e.get("scopeId"))):
                    add(pat, [nid], [e], reason="alias without evidence or scope")
        elif pat == "PAT-019":
            for e in out:
                if not e["evidenceRefs"] or not e["sourceOccurrenceRefs"]:
                    add(pat, [nid], [e])
        if len(findings) == before or not state["truncated"]:
            returned.add(o["id"])
    sccs, cut = _cycles(graph, idx, max_steps)
    if cut:
        state["truncated"] = True
    else:
        for comp in sccs:
            add("PAT-013", comp, [e for c in comp for e in idx["fwd"].get(c, ()) if e["toNodeId"] in comp and _live(e)])
        if not state["truncated"]:
            returned.update(o["id"] for o in obligation_rows if o["status"] == "open" and o["patternId"] == "PAT-013")
    rows = [dict(o, status="returned") if o["id"] in returned else o for o in obligation_rows]
    frontier = [o["id"] for o in rows if o["status"] == "open"]
    return dict(findings=findings, obligations=rows, frontier=frontier, truncated=state["truncated"],
                complete=False if (state["truncated"] or frontier or graph["errors"]) else None,
                policyDigest=repr(sorted(policy.items())))


def rates(graph, obligation_rows, expected_sources, parsed_sources):
    """Separate counters. None of them claims semantic completeness."""
    live = [o for o in obligation_rows if o["status"] != "excluded"]
    return dict(nodes=len(graph["nodes"]), edges=len(graph["edges"]),
                obligationsReturned=sum(1 for o in live if o["status"] == "returned"), obligationsTotal=len(live),
                unparsedSources=sorted(set(expected_sources) - set(parsed_sources)),
                confirmedEdges=sum(1 for e in graph["edges"] if e["reviewState"] == "CONFIRMED"),
                proposedEdges=sum(1 for e in graph["edges"] if e["reviewState"] == "PROPOSED"))


def mark_stale(graph, obligation_rows, changed_occurrences):
    """Edges citing a changed occurrence become STALE and obligations on their endpoints become 'stale' (kept)."""
    changed = set(changed_occurrences)
    hit = {e["edgeId"] for e in graph["edges"] if changed & set(e["sourceOccurrenceRefs"])}
    nodes = {x for e in graph["edges"] if e["edgeId"] in hit for x in (e["fromNodeId"], e["toNodeId"])}
    edges = [dict(e, reviewState="STALE") if e["edgeId"] in hit else e for e in graph["edges"]]
    rows = [dict(o, status="stale") if o["nodeId"] in nodes and o["status"] != "excluded" else o
            for o in obligation_rows]
    return dict(graph, edges=edges), rows
