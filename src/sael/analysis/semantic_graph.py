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
PATTERNS.update({f'PAT-{i:03}': name for i, name in {
    3: 'multiple transitions', 4: 'overlapping guards', 5: 'unspecified guards', 6: 'missing priority',
    7: 'exception propagation', 8: 'reset impact', 9: 'clock crossing', 10: 'power crossing',
    11: 'shared resource', 12: 'temporal dependency', 14: 'hierarchical constraints',
    15: 'missing RTL mapping', 16: 'missing verification mapping', 17: 'numeric constraints',
    20: 'missing common constraints'}.items()})
RESOURCE_KINDS = ("Resource", "Register", "BitField", "Memory", "State", "Signal")
APPLICABLE = {"PAT-001": RESOURCE_KINDS, "PAT-002": RESOURCE_KINDS, "PAT-013": NODE_KINDS,
              "PAT-018": NODE_KINDS, "PAT-019": NODE_KINDS}
APPLICABLE.update({f'PAT-{i:03}': kinds for i, kinds in {
    3: ('State',), 4: ('Event', 'Action', 'Condition'), 5: ('Event', 'Action'), 6: RESOURCE_KINDS,
    7: ('Constraint', 'Requirement'), 8: RESOURCE_KINDS, 9: ('Signal', 'Interface', 'State'),
    10: ('Signal', 'Interface', 'State'), 11: ('Resource', 'Memory', 'Register', 'BitField'),
    12: ('Event', 'Action'), 14: ('Constraint', 'Requirement'), 15: ('Requirement',),
    16: ('Requirement',), 17: ('Parameter', 'Signal', 'BitField'), 20: ('Requirement', 'Constraint')
}.items()})
UPDATE_EDGES = ("UPDATES", "WRITES")
DEPENDENCY_EDGES = ("READS", "WRITES", "UPDATES", "TRIGGERS", "GUARDS", "PRECEDES", "TRANSITIONS_TO")
CONDITION_OPS = ("AND", "OR", "NOT", "ATOM")
UNKNOWN_FIELDS = ("width", "signed", "clockDomain", "resetDomain", "powerDomain")


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def node_key(n):
    return (n.get("projectId"), n.get("snapshotId"), n.get("profileId"), n.get("scopeId"),
            tuple(n.get("path") or ()), n.get("kind"), n.get("name"))


def _check_condition(c):
    """None = unspecified. AND/OR/NOT keep multi-input relations in one AST (AND is never split into ORed edges)."""
    if c is None:
        return True
    pending, count = [(c, 0)], 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if depth > 64 or count > 1024 or not isinstance(node, dict) or node.get("op") not in CONDITION_OPS:
            return False
        if node["op"] == "ATOM":
            if not _text(node.get("ref")):
                return False
            continue
        args = node.get("args")
        if not isinstance(args, list) or not args or node["op"] == "NOT" and len(args) != 1 \
                or count + len(pending) + len(args) > 1024:
            return False
        pending.extend((arg, depth + 1) for arg in args)
    return True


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
        elif (not isinstance(n.get('path', []), (list, tuple))
              or any(not _text(part) for part in n.get('path', []))
              or any(n.get(k) is not None and not _text(n[k]) for k in ('projectId', 'snapshotId', 'profileId'))):
            errors.append(dict(id=nid, code='NODE_IDENTITY_INVALID'))
        elif node_key(n) in keys:
            errors.append(dict(id=nid, code="DUPLICATE_KEY", sameAs=keys[node_key(n)]))
        elif n.get('numericContract') is not None and not isinstance(n['numericContract'], dict):
            errors.append(dict(id=nid, code='NUMERIC_CONTRACT_INVALID'))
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
        elif state == 'CONFIRMED' and not (e.get('evidenceRefs') and e.get('sourceOccurrenceRefs')):
            code = 'CONFIRMATION_EVIDENCE_MISSING'
        elif state == 'CONFIRMED' and e['kind'] == 'ALIAS_OF' and any(
                out_n[e['fromNodeId']].get(k) != out_n[e['toNodeId']].get(k)
                for k in ('projectId', 'snapshotId', 'profileId', 'scopeId')):
            code = 'ALIAS_SCOPE_MISMATCH'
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
    return e["reviewState"] not in ("REJECTED", "STALE") and not e.get('sourceStale', False)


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


def run_patterns(graph, obligation_rows, policy, cursor=None):
    """policy: {maxFindings, maxSteps}. -> findings, obligations (returned/open), frontier, truncated, policyDigest.
    A truncated run never reports success: unreturned obligations stay open and are listed in frontier."""
    max_f, max_steps = policy.get("maxFindings", 100), policy.get("maxSteps", 100000)
    idx = index(graph)
    findings, returned, state = [], set(), {"truncated": False}
    cursor = cursor or dict(phase='obligations', index=0, offset=0)
    if cursor.get('phase') not in ('obligations', 'cycles') or type(cursor.get('index')) is not int or \
            type(cursor.get('offset')) is not int or cursor['index'] < 0 or cursor['offset'] < 0:
        raise ValueError('invalid exploration cursor')
    position = dict(phase=cursor['phase'], index=0, offset=0)
    next_cursor = None
    for i, ob in enumerate(obligation_rows):
        if ob['status'] == 'open' and ob['patternId'] != 'PAT-013' and (
                cursor['phase'] == 'cycles' or i < cursor['index']):
            returned.add(ob['id'])

    def add(pat, node_ids, edges, **kw):
        nonlocal next_cursor
        ordinal = position['offset']
        position['offset'] += 1
        if position.get('skip', 0) > ordinal:
            return
        if state['truncated']:
            return
        if len(findings) >= max_f:
            state["truncated"] = True
            next_cursor = dict(phase=position['phase'], index=position['index'], offset=ordinal)
            return
        findings.append(dict(patternId=pat, nodeIds=node_ids, edgeIds=sorted(e["edgeId"] for e in edges),
                             conditions={e["edgeId"]: e.get("condition") for e in edges},
                             evidenceRefs=sorted({r for e in edges for r in e["evidenceRefs"]}),
                             status="CANDIDATE", **kw))

    steps = 0
    for i, o in enumerate(obligation_rows):
        if cursor['phase'] == 'cycles' or i < cursor['index']:
            continue
        if o["status"] != "open" or o["patternId"] == "PAT-013":
            continue
        if state["truncated"]:
            break
        position.update(phase='obligations', index=i, offset=0,
                        skip=cursor['offset'] if i == cursor['index'] else 0)
        nid, pat = o["nodeId"], o["patternId"]
        into = [e for e in idx["rev"].get(nid, ()) if _live(e)]
        out = [e for e in idx["fwd"].get(nid, ()) if _live(e)]
        steps += 1 + len(into) + len(out)
        if steps > max_steps:
            state['truncated'] = True
            next_cursor = dict(phase='obligations', index=i, offset=0)
            if 1 + len(into) + len(out) > max_steps:
                next_cursor['reason'] = 'OBLIGATION_STEP_BUDGET'
            break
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
        elif pat == 'PAT-003':
            transitions = list({e['edgeId']: e for e in out + into if e['kind'] == 'TRANSITIONS_TO'}.values())
            if len(transitions) > 1:
                add(pat, [nid], transitions, reason='multiple transition candidates')
        elif pat == 'PAT-004':
            guards = list({e['edgeId']: e for e in out + into if e['kind'] == 'GUARDS' and e.get('condition') is not None}.values())
            groups = {}
            for e in guards:
                groups.setdefault(repr(e['condition']), []).append(e)
            for group in groups.values():
                if len(group) > 1:
                    add(pat, [nid], group, reason='identical guard expressions')
        elif pat == 'PAT-005':
            for e in out:
                if e['kind'] in ('GUARDS', 'TRIGGERS') and e.get('condition') is None:
                    add(pat, [nid], [e], reason='guard unspecified')
        elif pat == 'PAT-006':
            updates = [e for e in into if e['kind'] in UPDATE_EDGES]
            writers = {e['fromNodeId'] for e in updates}
            priority = any(e['kind'] == 'PRIORITY_OVER' and e['toNodeId'] in writers
                           for w in writers for e in idx['fwd'].get(w, ()) if _live(e))
            if len(writers) > 1 and not priority:
                add(pat, [nid], updates, reason='priority or concurrency needs review')
        elif pat in ('PAT-007', 'PAT-014'):
            kind = 'EXCEPTION_TO' if pat == 'PAT-007' else 'CONTAINS'
            for e in out:
                if e['kind'] == kind and e.get('condition') is None:
                    add(pat, [nid, e['toNodeId']], [e], reason='scope or condition needs review')
        elif pat == 'PAT-008':
            for e in into:
                if e['kind'] == 'RESET_BY':
                    add(pat, [nid, e['fromNodeId']], [e], reason='review reset impact')
        elif pat in ('PAT-009', 'PAT-010'):
            field = 'clockDomain' if pat == 'PAT-009' else 'powerDomain'
            domain = graph['nodes'][nid].get(field)
            for e in out + into:
                other = e['toNodeId'] if e['fromNodeId'] == nid else e['fromNodeId']
                other_domain = graph['nodes'][other].get(field)
                if domain and other_domain and domain != other_domain and e['kind'] in DEPENDENCY_EDGES:
                    add(pat, [nid, other], [e], reason='domain crossing candidate')
        elif pat == 'PAT-011':
            sharing = [e for e in into if e['kind'] == 'SHARES_RESOURCE']
            if len({e['fromNodeId'] for e in sharing}) > 1:
                add(pat, [nid], sharing, reason='shared resource users')
        elif pat == 'PAT-012':
            for e in out:
                if e['kind'] == 'PRECEDES' and e.get('timing') is None:
                    add(pat, [nid, e['toNodeId']], [e], reason='timing unspecified')
        elif pat in ('PAT-015', 'PAT-016'):
            kind = 'IMPLEMENTED_BY' if pat == 'PAT-015' else 'VERIFIED_BY'
            if not any(e['kind'] == kind for e in out):
                add(pat, [nid], [], reason='mapping absent from current graph')
        elif pat == 'PAT-017':
            contract = graph['nodes'][nid].get('numericContract') or {}
            for e in out + into:
                other = e['toNodeId'] if e['fromNodeId'] == nid else e['fromNodeId']
                other_contract = graph['nodes'][other].get('numericContract') or {}
                if any(contract[k] != other_contract[k] for k in contract.keys() & other_contract.keys()
                       if contract[k] is not None and other_contract[k] is not None):
                    add(pat, [nid, other], [e], reason='numeric contract difference')
        elif pat == 'PAT-020':
            if graph['nodes'][nid].get('commonConstraintExpected') is True and not any(
                    e['kind'] == 'CONSTRAINS' for e in into):
                add(pat, [nid], [], reason='expected common constraint absent')
        if not state["truncated"]:
            returned.add(o["id"])
    if not state['truncated']:
        sccs, cut = _cycles(graph, idx, max_steps)
        if cut:
            state['truncated'] = True
            next_cursor = dict(phase='cycles', index=0, offset=0, reason='CYCLE_STEP_BUDGET')
        else:
            for i, comp in enumerate(sccs):
                if cursor['phase'] == 'cycles' and i < cursor['index']:
                    continue
                position.update(phase='cycles', index=i, offset=0, skip=0)
                add("PAT-013", comp, [e for c in comp for e in idx["fwd"].get(c, ()) if e["toNodeId"] in comp and _live(e)])
                if state['truncated']:
                    break
            if not state['truncated']:
                returned.update(o["id"] for o in obligation_rows if o["status"] == "open" and o["patternId"] == "PAT-013")
    rows = [dict(o, status="returned") if o["id"] in returned else o for o in obligation_rows]
    frontier = [o["id"] for o in rows if o["status"] == "open"]
    return dict(findings=findings, obligations=rows, frontier=frontier, truncated=state["truncated"], cursor=next_cursor,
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
