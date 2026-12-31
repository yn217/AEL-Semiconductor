"""SEC-019 candidate: cross-reference extraction, resolution, multi-hop tracing, coverage.

Resolution, availability, semantic, applicability and review are separate axes.
Similarity search only produces candidates; nothing here promotes an implicit
relation to a formal spec or sets APPROVED on behalf of AI.
"""
import re
from collections import deque

RESOLUTION = frozenset({"PENDING", "RESOLVED", "AMBIGUOUS", "NOT_FOUND", "SEARCH_INCOMPLETE", "STALE"})
AVAILABILITY = frozenset({"AVAILABLE", "MISSING", "ACCESS_DENIED", "UNSUPPORTED", "UNREADABLE"})
SEMANTIC = frozenset({"PENDING", "CONFIRMED", "UNCERTAIN", "CONFLICT"})
APPLICABILITY = frozenset({"TRUE", "FALSE", "UNKNOWN", "CONFLICT"})
REVIEW = frozenset({"PENDING", "APPROVED", "REJECTED", "STALE"})
RELATIONS = frozenset({
    "DEFINES", "CONSTRAINS", "EXCEPTION_TO", "OVERRIDES", "DEPENDS_ON", "ILLUSTRATES",
    "NORMATIVE_REFERENCE", "INFORMATIVE_REFERENCE", "ALIAS_OF", "CANDIDATE_RELATED",
})

# (kind, element kind searched, pattern). Explicit patterns need a number/label.
_EXPLICIT = (
    ("REF-001", "anchor", re.compile(r"\[[^\]\n]+\]\(#([A-Za-z0-9_.:-]+)\)")),
    ("REF-002", "table", re.compile(r"表\s*(\d+(?:-\d+)*)")),
    ("REF-003", "figure", re.compile(r"図\s*(\d+(?:-\d+)*)")),
    ("REF-005", "footnote", re.compile(r"脚注\s*([A-Za-z0-9]+)")),
    ("REF-001", "section", re.compile(r"(?:第\s*)?(\d+(?:\.\d+)*)\s*(?:章|節)")),
    ("REF-001", "section", re.compile(r"(?:section|clause)\s+(\d+(?:\.\d+)*)", re.I)),
    ("REF-018", "external", re.compile(r"\b(IEEE\s+\d+(?:\.\d+)?(?:-\d{4})?|ISO(?:/IEC)?\s+\d+(?:-\d+)?(?::\d{4})?|IEC\s+\d+(?:-\d+)?(?::\d{4})?)\b", re.I)),
)
# Natural-language mentions are candidates only: label is a keyword to look up.
_IMPLICIT = (
    ("REF-011", "共通Reset仕様"), ("REF-010", "共通仕様"), ("REF-012", "共通Clock仕様"),
    ("REF-020", "前述"), ("REF-020", "下記"),
)


def _fail(msg):
    raise ValueError(msg)


def extract_references(element):
    """Mechanical extraction from one source element; returns mention records.

    An element with no mention returns [] and the caller must still record the
    obligation as 'no reference found' with the scanned text as evidence.
    """
    text = element.get("text", "")
    found = []
    for kind, ekind, pat in _EXPLICIT:
        for m in pat.finditer(text):
            mention = {"referenceKind": kind, "targetElementKind": ekind, "label": m.group(1),
                       "mention": m.group(0), "origin": "EXPLICIT", "start": m.start(), "end": m.end()}
            if ekind == "external":
                version = re.search(r"(?:-|:)(\d{4})$", m.group(1))
                mention["external"] = dict(designation=m.group(1), edition=version.group(1) if version else None,
                                           publisher=m.group(1).split()[0].upper(), access="NOT_VERIFIED")
            found.append(mention)
    for kind, word in _IMPLICIT:
        for match in re.finditer(re.escape(word), text):
            found.append({"referenceKind": kind, "targetElementKind": None, "label": word,
                          "mention": word, "origin": "CANDIDATE", "start": match.start(), "end": match.end()})
    return found


def build_index(documents):
    """documents: {docId: {revisionId, elements:[{occurrenceId, sourceId, kind, label, text, scope?}]}}."""
    index = {}
    for doc_id, doc in documents.items():
        for el in doc["elements"]:
            target = {"documentId": doc_id, "revisionId": doc["revisionId"], "sourceId": el["sourceId"],
                      "occurrenceId": el["occurrenceId"], "scope": el.get("scope")}
            keys = {(el["kind"], el["label"])}
            if el.get("anchor"):
                keys.add(("anchor", el["anchor"]))
            for alias in el.get("aliases", ()):
                if isinstance(alias, dict) and alias.get("approved") is True and isinstance(alias.get("label"), str):
                    keys.add((el["kind"], alias["label"]))
            for key in keys:
                index.setdefault(key, []).append(target)
    return index


def resolve(mention, source_doc_id, index, *, revision_constraint=None, scope=None,
            unreadable_regions=(), search_limit=None):
    """Return resolution fields for one mention. Never forces a unique result."""
    if mention["origin"] == "CANDIDATE":
        return {"targetCandidates": [], "resolutionState": "PENDING", "availabilityState": "AVAILABLE",
                "reason": "implicit mention needs candidate search/review"}
    if mention.get("targetElementKind") == "external":
        return dict(targetCandidates=[], resolutionState="PENDING", availabilityState="MISSING",
                    reason="external source not provided")
    if mention["referenceKind"] in unreadable_regions:
        return {"targetCandidates": [], "resolutionState": "PENDING", "availabilityState": "UNREADABLE",
                "reason": "unparsed region"}
    cands = list(index.get((mention["targetElementKind"], mention["label"]), []))
    if search_limit is not None and len(cands) > search_limit:
        return {"targetCandidates": cands[:search_limit], "resolutionState": "SEARCH_INCOMPLETE",
                "availabilityState": "AVAILABLE", "reason": "search limit reached"}
    same = [c for c in cands if c["documentId"] == source_doc_id]
    pool = same if mention.get("targetElementKind") == "anchor" else (same or cands)
    if revision_constraint:
        pool = [c for c in pool if c["revisionId"] == revision_constraint]
    if scope:
        pool = [c for c in pool if c["scope"] in (None, scope)]
    if not pool:
        return {"targetCandidates": [], "resolutionState": "NOT_FOUND", "availabilityState": "MISSING",
                "reason": "no target"}
    if len(pool) > 1:
        return {"targetCandidates": pool, "resolutionState": "AMBIGUOUS", "availabilityState": "AVAILABLE",
                "reason": "multiple candidates"}
    t = pool[0]
    if revision_constraint is None or (scope is None and t["scope"] is not None):
        # unique but version/scope not confirmed: keep as candidate, do not auto-fix
        return {"targetCandidates": pool, "resolutionState": "AMBIGUOUS", "availabilityState": "AVAILABLE",
                "reason": "unique match without revision/scope confirmation"}
    return {"targetCandidates": pool, "resolutionState": "RESOLVED", "availabilityState": "AVAILABLE",
            "reason": "unique match"}


def make_edge(edge_id, scope_id, source_occurrence_id, mention, resolution, *, evidence_refs=(),
              source_document_id=None, source_revision_id=None):
    edge = {
        "referenceId": edge_id, "scopeId": scope_id, "sourceOccurrenceId": source_occurrence_id,
        "referenceKind": mention["referenceKind"], "mention": mention["mention"], "origin": mention["origin"],
        "targetCandidates": resolution["targetCandidates"], "resolutionState": resolution["resolutionState"],
        "availabilityState": resolution["availabilityState"], "semanticState": "PENDING",
        "relationKind": "CANDIDATE_RELATED" if mention["origin"] == "CANDIDATE" else None,
        "applicabilityState": "UNKNOWN", "evidenceRefs": list(evidence_refs), "reviewState": "PENDING",
        "history": [],
    }
    if mention.get("external"):
        edge["external"] = mention["external"]
    if source_document_id is not None:
        edge["sourceDocumentId"] = source_document_id
        edge["sourceRevisionId"] = source_revision_id
    validate_edge(edge)
    return edge


def validate_edge(edge):
    for key, allowed in (("resolutionState", RESOLUTION), ("availabilityState", AVAILABILITY),
                         ("semanticState", SEMANTIC), ("applicabilityState", APPLICABILITY),
                         ("reviewState", REVIEW)):
        if edge[key] not in allowed:
            _fail(f"{edge['referenceId']}: invalid {key} {edge[key]!r}")
    if edge["relationKind"] is not None and edge["relationKind"] not in RELATIONS:
        _fail(f"{edge['referenceId']}: invalid relationKind")
    if edge["origin"] == "CANDIDATE" and edge["relationKind"] not in (None, "CANDIDATE_RELATED") \
            and edge["reviewState"] != "APPROVED":
        _fail(f"{edge['referenceId']}: implicit candidate promoted without approval")
    if edge["applicabilityState"] == "FALSE" and (not edge["evidenceRefs"] or edge["reviewState"] != "APPROVED"):
        _fail(f"{edge['referenceId']}: applicability FALSE needs evidence and approval")
    if edge["resolutionState"] == "RESOLVED" and len(edge["targetCandidates"]) != 1:
        _fail(f"{edge['referenceId']}: RESOLVED requires exactly one target")
    if edge["resolutionState"] == "RESOLVED" and edge["availabilityState"] != "AVAILABLE":
        _fail(f"{edge['referenceId']}: RESOLVED requires an available target")


def update_edge(edge, actor, **changes):
    """Apply changes with history. AI actors cannot set review APPROVED/REJECTED."""
    if changes.get("reviewState") in ("APPROVED", "REJECTED") and actor.get("kind") != "HUMAN":
        _fail("only a human reviewer may approve or reject")
    before = {k: edge[k] for k in changes}
    new = {**edge, **changes}
    validate_edge(new)
    edge.update(changes)
    edge["history"].append({"actor": actor.get("id"), "before": before, "after": dict(changes)})
    return edge


def trace_reviewed(edges, start, max_depth=4, max_edges=10000):
    """Trace reviewed edges, retaining alternate incoming paths and bounded frontiers."""
    if not isinstance(start, str) or type(max_depth) is not int or not 1 <= max_depth <= 20:
        raise ValueError('invalid trace parameters')
    if type(max_edges) is not int or not 1 <= max_edges <= 10000:
        raise ValueError('invalid trace edge limit')
    by_source = {}
    for edge in edges:
        by_source.setdefault(edge['sourceOccurrenceId'], []).append(edge)
    queue = deque([(start, [start])])
    visited, paths, frontier, graph = set(), [], [], {}
    count = 0
    while queue:
        oid, path = queue.popleft()
        if oid in visited:
            continue
        visited.add(oid)
        for edge in by_source.get(oid, ()):
            if count >= max_edges:
                frontier.append(dict(occurrenceId=oid, referenceId=edge['referenceId'],
                                     reason='EDGE_LIMIT'))
                frontier.extend(dict(occurrenceId=q[0], reason='EDGE_LIMIT') for q in queue)
                queue.clear()
                break
            count += 1
            if (edge['resolutionState'] != 'RESOLVED' or edge['reviewState'] != 'APPROVED'
                    or edge.get('availabilityState') != 'AVAILABLE'):
                frontier.append(dict(referenceId=edge['referenceId'], reason='UNREVIEWED_OR_UNRESOLVED'))
                continue
            if edge.get('applicabilityState') == 'FALSE':
                frontier.append(dict(referenceId=edge['referenceId'], reason='NOT_APPLICABLE'))
                continue
            target = edge['targetCandidates'][0]['occurrenceId']
            paths.append(dict(referenceId=edge['referenceId'], path=path + [target],
                              relationKind=edge.get('relationKind'), applicability=edge.get('applicabilityState')))
            graph.setdefault(oid, set()).add(target)
            if target not in visited:
                if len(path) >= max_depth + 1:
                    frontier.append(dict(referenceId=edge['referenceId'], occurrenceId=target, reason='DEPTH_LIMIT'))
                else:
                    queue.append((target, path + [target]))
    # Iterative Kosaraju keeps deep graphs off the Python call stack.
    reverse = {}
    for source, targets in graph.items():
        reverse.setdefault(source, set())
        for target in targets:
            reverse.setdefault(target, set()).add(source)
    seen, order = set(), []
    for root in sorted(reverse):
        stack = [(root, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                stack.append((node, True))
                stack.extend((t, False) for t in sorted(graph.get(node, ()), reverse=True) if t not in seen)
    seen, components = set(), []
    for root in reversed(order):
        if root in seen:
            continue
        component, stack = [], [root]
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            component.append(node)
            stack.extend(reverse.get(node, ()))
        if len(component) > 1 or root in graph.get(root, ()):
            components.append(sorted(component))
    return dict(visited=sorted(visited), paths=paths, cycles=components, frontier=frontier)


def trace(documents, start_occurrence_id, *, max_depth, scope_id="SCOPE", revision_constraints=None):
    """Follow references multi-hop. Returns edges, cycles, frontier; never loops forever."""
    if type(max_depth) is not int or not 0 <= max_depth <= 20:
        raise ValueError("invalid max_depth")
    index = build_index(documents)
    by_occ = {el["occurrenceId"]: (d, el) for d, doc in documents.items() for el in doc["elements"]}
    if start_occurrence_id not in by_occ:
        raise ValueError("unknown start occurrence")
    constraints = revision_constraints or {}
    edges, frontier, cycles, paths = [], [], [], {}
    visited = set()
    graph = {}
    stack = [(start_occurrence_id, 0, (start_occurrence_id,))]
    while stack:
        occ, depth, path = stack.pop()
        if occ in visited:
            paths.setdefault(occ, []).append(path)
            continue
        visited.add(occ)
        paths.setdefault(occ, []).append(path)
        doc_id, el = by_occ[occ]
        for n, m in enumerate(extract_references(el)):
            res = resolve(m, doc_id, index, revision_constraint=constraints.get(doc_id) or documents[doc_id]["revisionId"])
            edge = make_edge(f"REF-{occ}-{n}", scope_id, occ, m, res, source_document_id=doc_id,
                             source_revision_id=documents[doc_id]["revisionId"])
            edges.append(edge)
            if edge["resolutionState"] != "RESOLVED":
                continue
            tgt = edge["targetCandidates"][0]["occurrenceId"]
            graph.setdefault(occ, set()).add(tgt)
            if tgt in path:
                cycles.append(list(path[path.index(tgt):]) + [tgt])
            elif depth + 1 > max_depth:
                frontier.append({"occurrenceId": tgt, "fromEdge": edge["referenceId"], "reason": "DEPTH_LIMIT"})
            else:
                stack.append((tgt, depth + 1, path + (tgt,)))
    return {"edges": edges, "cycles": cycles, "frontier": frontier, "visited": sorted(visited),
            "pathsPerOccurrence": {k: v for k, v in paths.items() if len(v) > 1}}


def coverage(edges, *, source_scan_complete):
    """Separate numerators/denominators; zero denominator -> None; provisional if scan incomplete."""
    def rate(num, den):
        return None if den == 0 else {"numerator": num, "denominator": den}
    discovered = len(edges)
    resolved = [e for e in edges if e["resolutionState"] == "RESOLVED"]
    fetched = [e for e in resolved if e["availabilityState"] == "AVAILABLE"]
    confirmed = [e for e in fetched if e["semanticState"] == "CONFIRMED"]
    applied = [e for e in confirmed if e["applicabilityState"] in ("TRUE", "FALSE")]
    approved = [e for e in applied if e["reviewState"] == "APPROVED"]
    return {
        "denominatorState": "FINAL" if source_scan_complete else "PROVISIONAL",
        "discovered": discovered,
        "resolution": rate(len(resolved), discovered),
        "availability": rate(len(fetched), len(resolved)),
        "semantic": rate(len(confirmed), len(fetched)),
        "applicability": rate(len(applied), len(confirmed)),
        "approval": rate(len(approved), len(applied)),
        "unresolved": [e["referenceId"] for e in edges if e["resolutionState"] != "RESOLVED"],
        "unknownApplicability": [e["referenceId"] for e in edges if e["applicabilityState"] == "UNKNOWN"],
        "recallNote": "rates are over discovered references only; not Recall of all references",
    }


def mark_stale(edges, changed_documents):
    """changed_documents: {docId: newRevisionId}. Old targets stay in history; nothing is migrated."""
    stale = []
    for e in edges:
        source_changed = e.get("sourceDocumentId") in changed_documents and \
            e.get("sourceRevisionId") != changed_documents[e["sourceDocumentId"]]
        if e["resolutionState"] != "STALE" and (source_changed or any(
                c["documentId"] in changed_documents and c["revisionId"] != changed_documents[c["documentId"]]
                for c in e["targetCandidates"])):
            e["history"].append({"actor": "system", "before": {"resolutionState": e["resolutionState"],
                                                                "reviewState": e["reviewState"]},
                                 "after": {"resolutionState": "STALE", "reviewState": "STALE"}})
            e["resolutionState"], e["reviewState"] = "STALE", "STALE"
            stale.append(e["referenceId"])
    return stale
