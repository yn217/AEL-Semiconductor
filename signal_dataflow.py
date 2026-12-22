"""Structural signal dependency exploration over 89/92-style dependency edges (docs/75 6.2).

Edges are structural dependencies, not measured propagation. Ranges are
normalized inclusive (lo, hi) LSB indices; None means unknown width/dynamic.
"""
from collections import defaultdict, deque

_RANK = {"exact": 0, "conservative": 1, "unknown": 2}
_CONTROL = {"control", "clock", "reset"}
_STOPS = {"ff", "cdc"}


def _worse(*values):
    return max(values, key=lambda v: _RANK.get(v, 2))


def _overlap(a, b):
    if a is None or b is None:
        return None  # cannot decide
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return (lo, hi) if lo <= hi else ()


def _map_slice(edge, selected, direction):
    """Return (target ranges, certainty) or None when the slice does not overlap."""
    src, dst = (edge["fromEndpoint"], edge["toEndpoint"]) if direction == "down" else \
        (edge["toEndpoint"], edge["fromEndpoint"])
    here, there = src.get("range"), dst.get("range")
    certainty = edge.get("certainty", "unknown")
    if src.get("dynamic") or dst.get("dynamic"):
        certainty = _worse(certainty, "conservative")
        here = there = None
    if here is None or selected is None:
        return [there], _worse(certainty, "conservative")
    if not _overlap(selected, here):
        return None
    segments = edge.get("bitMapping")
    if not segments:
        if there is None:
            return [None], _worse(certainty, "conservative")
        if here[1] - here[0] != there[1] - there[0]:
            return [there], _worse(certainty, "conservative")
        shift = there[0] - here[0]
        part = _overlap(selected, here)
        return [(part[0] + shift, part[1] + shift)], certainty
    if there is None:
        return [None], _worse(certainty, "conservative")
    out = []
    for seg in segments:
        s_off, t_off = (seg["sourceLsbOffset"], seg["targetLsbOffset"]) if direction == "down" else \
            (seg["targetLsbOffset"], seg["sourceLsbOffset"])
        length = seg["length"]
        mine = (here[0] + s_off, here[0] + s_off + length - 1)
        part = _overlap(selected, mine)
        if not part:
            continue
        a, b = part[0] - mine[0], part[1] - mine[0]
        if seg.get("order") == "reverse":
            a, b = length - 1 - b, length - 1 - a
        out.append((there[0] + t_off + a, there[0] + t_off + b))
    return (out, certainty) if out else None


def build_index(edges):
    index = {"down": defaultdict(list), "up": defaultdict(list)}
    for edge in edges:
        f, t = edge["fromEndpoint"], edge["toEndpoint"]
        index["down"][(f["instanceRef"], f["signalRef"])].append(edge)
        index["up"][(t["instanceRef"], t["signalRef"])].append(edge)
    return index


def explore(index, query, expand=()):
    """Walk the reverse index from query; stop at FF/CDC unless the user expanded it.

    query: instanceRef, signalRef, selection ((lo, hi) or None), direction up/down/both,
    maxDepth, nodeBudget, includeControl, stopAtSequential.
    expand: dependencyRefs whose FF/CDC boundary the user chose to cross.
    """
    directions = ("up", "down") if query.get("direction", "both") == "both" else (query["direction"],)
    for d in directions:
        if d not in ("up", "down"):
            raise ValueError("invalid direction")
    max_depth = query.get("maxDepth", 8)
    budget = query.get("nodeBudget", 1000)
    if not isinstance(max_depth, int) or not isinstance(budget, int) or max_depth < 0 or budget < 1:
        raise ValueError("invalid limits")
    stop_seq = query.get("stopAtSequential", True)
    control = query.get("includeControl", False)
    expand = set(expand)

    visited, edges, frontier, cycles = set(), [], [], []
    status, reason = "ready", None
    for direction in directions:
        start = (query["instanceRef"], query["signalRef"], query.get("selection"), direction)
        queue = deque([(start, 0, "exact")])
        visited.add(start)
        while queue:
            (inst, sig, sel, _), depth, acc = queue.popleft()
            for edge in index[direction].get((inst, sig), ()):
                if edge.get("kind", "data") in _CONTROL and not control:
                    continue
                mapped = _map_slice(edge, sel, direction)
                if mapped is None:
                    continue
                targets, certainty = mapped
                certainty = _worse(acc, certainty)
                end = edge["toEndpoint"] if direction == "down" else edge["fromEndpoint"]
                record = {"dependencyRef": edge["dependencyRef"], "direction": direction,
                          "fromEndpoint": edge["fromEndpoint"], "toEndpoint": edge["toEndpoint"],
                          "kind": edge.get("kind", "data"), "certainty": certainty,
                          "boundary": edge.get("boundary"),
                          "guardRefs": list(edge.get("guardRefs", ())),
                          "guardStatus": "condition_not_selection" if edge.get("guardRefs") else None,
                          "sourceSpans": edge.get("sourceSpans", [])}
                if len(edges) >= budget:
                    status, reason = "partial", "nodeBudget"
                    break
                edges.append(record)
                boundary = edge.get("boundary")
                if stop_seq and boundary in _STOPS and edge["dependencyRef"] not in expand:
                    frontier.append({"dependencyRef": edge["dependencyRef"], "boundary": boundary,
                                     "direction": direction})
                    continue
                for target in targets:
                    node = (end["instanceRef"], end["signalRef"], target, direction)
                    if node in visited:
                        cycles.append({"dependencyRef": edge["dependencyRef"], "node": node[:3],
                                       "direction": direction})
                        continue
                    if depth + 1 > max_depth:
                        status, reason = "partial", "maxDepth"
                        continue
                    visited.add(node)
                    queue.append((node, depth + 1, certainty))
            if reason == "nodeBudget":
                break
    return {"status": status, "reason": reason, "edges": edges, "frontier": frontier,
            "cycles": cycles, "visited": sorted(visited, key=repr)}
