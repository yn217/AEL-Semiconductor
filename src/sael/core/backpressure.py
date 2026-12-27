"""Bounded ready/valid backpressure path tracing (docs/backpressure-propagation-contract.md, EXT-116).

CANDIDATE contract: no schema/OpenAPI type; the Core decides, the UI only displays. Structural dependency only:
a reachable path is not proof of a stall, and no combinational SCC is not deadlock freedom. Nothing is inferred
for unknown kinds, cross-domain edges, or an exhausted budget (result is `partial`).
"""
from collections import deque

KINDS = ("comb", "sequential", "capacity", "ownership", "credit", "protocol", "cdc")
CERTAINTY = ("exact", "conservative", "unknown")
HOLD = {"comb": "none", "sequential": "register", "capacity": "buffer_space", "ownership": "owner",
        "credit": "credit_count", "protocol": "protocol_state", "cdc": "domain_boundary"}


def handshake_state(valid, ready):
    """valid=1 and ready=0 is offered-not-accepted; ready=0 alone is not a stall. None = unknown."""
    for name, v in (("valid", valid), ("ready", ready)):
        if v is not None and type(v) is not bool:
            raise ValueError(f"{name} must be True, False or None")
    if valid is False:
        return "idle"
    if valid is None or ready is None:
        return "unknown"
    return "transfer" if ready else "stalled"


def _edge(edge):
    if not isinstance(edge, dict) or edge.get("kind") not in KINDS or not edge.get("from") or not edge.get("to"):
        raise ValueError("invalid pressure edge")
    if edge.get("certainty", "exact") not in CERTAINTY:
        raise ValueError("invalid certainty")
    return edge


def comb_loops(edges, limit=10_000):
    """Combinational-only SCCs (self loops included). FF/CDC-crossing edges are excluded."""
    if len(edges) > limit:
        return {"status": "partial", "reason": "budget", "loops": []}
    graph, nodes = {}, set()
    for e in map(_edge, edges):
        nodes.update((e["from"], e["to"]))
        if e["kind"] == "comb":
            graph.setdefault(e["from"], []).append(e["to"])
    index, low, onstack, stack, loops, counter = {}, {}, set(), [], [], [0]
    for root in sorted(nodes):
        if root in index:
            continue
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        onstack.add(root)
        work = [(root, iter(graph.get(root, ())))]
        while work:
            node, it = work[-1]
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter[0]
                    counter[0] += 1
                    stack.append(nxt)
                    onstack.add(nxt)
                    work.append((nxt, iter(graph.get(nxt, ()))))
                    break
                if nxt in onstack:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    comp = []
                    while True:
                        n = stack.pop()
                        onstack.discard(n)
                        comp.append(n)
                        if n == node:
                            break
                    if len(comp) > 1 or node in graph.get(node, ()):
                        loops.append(sorted(comp))
    return {"status": "available", "loops": sorted(loops),
            "note": "candidate diagnostic; no loop found is not deadlock freedom"}


def trace_pressure(edges, source, stalled, domains=None, max_nodes=1000):
    """Walk cause->effect edges from `source`; each node is visited once so loops terminate.

    stalled=True reports the hold condition per edge kind; stalled=False reports reach only, with no hold.
    Edges that cross a domain (kind cdc or differing domains) are listed but not expanded.
    """
    if type(stalled) is not bool or not source or type(max_nodes) is not int or max_nodes < 1:
        raise ValueError("invalid trace request")
    domains = domains or {}
    out = {}
    for e in map(_edge, edges):
        out.setdefault(e["from"], []).append(e)
    seen, queue, reached, boundary, status = {source}, deque([source]), [], [], "complete"
    confidence = {source: "exact"}
    traversed = []
    while queue:
        node = queue.popleft()
        for e in sorted(out.get(node, ()), key=lambda x: (x["to"], x["kind"])):
            target = e["to"]
            crossing = e["kind"] == "cdc" or (bool(domains) and (
                not domains.get(node) or not domains.get(target) or domains[node] != domains[target]))
            if crossing:
                boundary.append({"from": node, "to": target, "kind": e["kind"], "reason": "domain_boundary"})
                status = "partial"
                continue
            certainty = e.get("certainty", "exact")
            path_certainty = ("unknown" if "unknown" in (confidence[node], certainty) else
                              "conservative" if "conservative" in (confidence[node], certainty) else "exact")
            if path_certainty == "unknown":
                reached.append({"from": node, "to": target, "kind": e["kind"], "certainty": certainty,
                                "pathCertainty": path_certainty, "hold": None, "status": "unknown",
                                "guardRef": e.get("guardRef"), "eventRelationRef": e.get("eventRelationRef"),
                                "holdCondition": None})
                boundary.append({"from": node, "to": target, "kind": e["kind"], "reason": "unknown_dependency"})
                status = "partial"
                continue
            # The traversal graph includes sequential edges. Keep the original
            # kind separately so only combinational edges enter the comb check.
            traversed.append({"from": node, "to": target, "kind": "comb", "originalKind": e["kind"]})
            if target in seen:
                continue
            if len(seen) >= max_nodes:
                status = "partial"
                continue
            seen.add(target)
            confidence[target] = path_certainty
            queue.append(target)
            reached.append({"from": node, "to": target, "kind": e["kind"], "certainty": certainty,
                            "pathCertainty": path_certainty,
                            "hold": HOLD[e["kind"]] if stalled else None,
                            "holdCondition": e.get("holdCondition") if stalled else None,
                            "guardRef": e.get("guardRef"), "eventRelationRef": e.get("eventRelationRef"),
                            "status": "possible" if path_certainty == "conservative" or not stalled else "propagates"})
    return {"source": source, "stalled": stalled, "status": status, "reached": reached,
            "boundary": boundary, "cycles": comb_loops(traversed, limit=len(traversed))["loops"],
            "combinationalLoops": comb_loops([dict(e, kind=e["originalKind"]) for e in traversed])["loops"],
            "endpoints": sorted(n for n in seen if not out.get(n)),
            "note": "structural path only; not a proof of stall or deadlock"}
