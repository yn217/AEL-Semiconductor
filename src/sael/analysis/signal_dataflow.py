"""Signal path contract (docs/75 6.1) and structural dependency exploration (docs/75 6.2).

Edges are structural dependencies, not measured propagation. Exploration ranges are
normalized inclusive (lo, hi) LSB indices; None means unknown width/dynamic.
"""
from collections import defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass

SELECTION_KINDS = ("whole", "packed_slice", "unpacked_index", "dynamic")
DIRECTIONS = ("upstream", "downstream")
EDGE_KINDS = ("data", "control", "connect", "clock", "reset")
CERTAINTIES = ("exact", "conservative", "unknown")
QUERY_FIELDS = ("snapshotId", "profileId", "instanceRef", "signalRef", "selection", "direction",
                "maxDepth", "nodeBudget", "includeControl", "stopAtSequential")
EDGE_FIELDS = ("dependencyRef", "fromEndpoint", "toEndpoint", "kind", "guardRefs", "certainty",
               "boundary", "sourceSpans")
ENDPOINT_FIELDS = ("instanceRef", "portOrSignalRef", "selection")
MAX_LIMIT = 1_000_000
MAX_SCANNED_EDGES = 20_000
MAX_RESULT_EDGES = 2_000


class ContractError(ValueError):
    pass


def _text(value, name):
    if not isinstance(value, str) or not value:
        raise ContractError(f"{name} must be a non-empty string")
    return value


def _int(value, name, low, high=MAX_LIMIT):
    if type(value) is not int or not low <= value <= high:
        raise ContractError(f"{name} must be an integer in {low}..{high}")
    return value


def _exact(obj, fields, name):
    if not isinstance(obj, dict):
        raise ContractError(f"{name} must be an object")
    missing = [f for f in fields if f not in obj]
    extra = [f for f in obj if f not in fields]
    if missing or extra:
        raise ContractError(f"{name} fields mismatch: missing={missing} extra={extra}")


@dataclass(frozen=True)
class EndpointSelection:
    kind: str
    msb: int | None = None
    lsb: int | None = None
    index: int | None = None


def parse_selection(obj):
    if not isinstance(obj, dict):
        raise ContractError("selection must be an object")
    kind = obj.get("kind")
    if kind not in SELECTION_KINDS:
        raise ContractError(f"selection.kind must be one of {SELECTION_KINDS}")
    allowed = {"whole": {"kind"}, "dynamic": {"kind"},
               "packed_slice": {"kind", "msb", "lsb"}, "unpacked_index": {"kind", "index"}}[kind]
    if set(obj) != allowed:
        raise ContractError(f"selection fields for {kind} must be {sorted(allowed)}")
    if kind == "packed_slice":
        return EndpointSelection(kind, msb=_int(obj["msb"], "msb", -MAX_LIMIT), lsb=_int(obj["lsb"], "lsb", -MAX_LIMIT))
    if kind == "unpacked_index":
        return EndpointSelection(kind, index=_int(obj["index"], "index", -MAX_LIMIT))
    return EndpointSelection(kind)


@dataclass(frozen=True)
class Endpoint:
    instanceRef: str
    portOrSignalRef: str
    selection: EndpointSelection


def parse_endpoint(obj):
    _exact(obj, ENDPOINT_FIELDS, "endpoint")
    return Endpoint(_text(obj["instanceRef"], "instanceRef"), _text(obj["portOrSignalRef"], "portOrSignalRef"),
                    parse_selection(obj["selection"]))


@dataclass(frozen=True)
class SignalPathQuery:
    snapshotId: str
    profileId: str
    instanceRef: str
    signalRef: str
    selection: EndpointSelection
    direction: str
    maxDepth: int
    nodeBudget: int
    includeControl: bool
    stopAtSequential: bool


def parse_query(obj):
    _exact(obj, QUERY_FIELDS, "SignalPathQuery")
    if obj["direction"] not in DIRECTIONS:
        raise ContractError(f"direction must be one of {DIRECTIONS}")
    for flag in ("includeControl", "stopAtSequential"):
        if type(obj[flag]) is not bool:
            raise ContractError(f"{flag} must be boolean")
    return SignalPathQuery(
        _text(obj["snapshotId"], "snapshotId"), _text(obj["profileId"], "profileId"),
        _text(obj["instanceRef"], "instanceRef"), _text(obj["signalRef"], "signalRef"),
        parse_selection(obj["selection"]), obj["direction"],
        _int(obj["maxDepth"], "maxDepth", 1), _int(obj["nodeBudget"], "nodeBudget", 1),
        obj["includeControl"], obj["stopAtSequential"])


@dataclass(frozen=True)
class PathEdge:
    dependencyRef: str
    fromEndpoint: Endpoint
    toEndpoint: Endpoint
    kind: str
    guardRefs: tuple
    certainty: str
    boundary: str | None
    sourceSpans: tuple
    bitMapping: tuple = ()


def parse_edge(obj):
    """Unknown certainty is accepted as-is; it is never upgraded to exact."""
    _exact({k: v for k, v in obj.items() if k != "bitMapping"} if isinstance(obj, dict) else obj,
           EDGE_FIELDS, "PathEdge")
    if obj["kind"] not in EDGE_KINDS:
        raise ContractError(f"kind must be one of {EDGE_KINDS}")
    if obj["certainty"] not in CERTAINTIES:
        raise ContractError(f"certainty must be one of {CERTAINTIES}")
    guards, spans = obj["guardRefs"], obj["sourceSpans"]
    if not isinstance(guards, list) or not all(isinstance(g, str) and g for g in guards):
        raise ContractError("guardRefs must be a list of non-empty strings")
    if not isinstance(spans, list) or not all(isinstance(s, dict) for s in spans):
        raise ContractError("sourceSpans must be a list of objects")
    boundary = obj["boundary"]
    if boundary is not None:
        _text(boundary, "boundary")
    from_ep, to_ep = parse_endpoint(obj["fromEndpoint"]), parse_endpoint(obj["toEndpoint"])
    if "dynamic" in (from_ep.selection.kind, to_ep.selection.kind) and obj["certainty"] == "exact":
        raise ContractError("dynamic selection cannot be certainty=exact")
    mapping = obj.get("bitMapping", [])
    if not isinstance(mapping, list):
        raise ContractError("bitMapping must be a list")
    for segment in mapping:
        _exact(segment, ("sourceLsbOffset", "targetLsbOffset", "length", "order"), "bitMapping segment")
        _int(segment["sourceLsbOffset"], "sourceLsbOffset", 0)
        _int(segment["targetLsbOffset"], "targetLsbOffset", 0)
        _int(segment["length"], "length", 1)
        if segment["order"] not in ("forward", "reverse"):
            raise ContractError("bitMapping order must be forward or reverse")
        for ep, offset in ((from_ep, segment["sourceLsbOffset"]), (to_ep, segment["targetLsbOffset"])):
            sel = ep.selection
            if sel.kind == "packed_slice" and offset + segment["length"] > abs(sel.msb - sel.lsb) + 1:
                raise ContractError("bitMapping exceeds endpoint selection")
    return PathEdge(_text(obj["dependencyRef"], "dependencyRef"), from_ep, to_ep, obj["kind"], tuple(guards),
                    obj["certainty"], boundary, tuple(dict(s) for s in spans), tuple(dict(s) for s in mapping))


@dataclass(frozen=True)
class StructuralPathResult:
    """Static structural dependencies only."""
    query: SignalPathQuery
    edges: tuple
    status: str = "ready"
    result_type = "structural"


@dataclass(frozen=True)
class PropagationObservation:
    """Measured propagation from a run; never merged with structural edges."""
    snapshotId: str
    runRef: str
    dependencyRef: str
    observedAt: str
    result_type = "measured"


def parse_structural_result(query_obj, edge_objs, *, snapshot_id=None, profile_id=None):
    query = parse_query(query_obj)
    if snapshot_id is not None and query.snapshotId != snapshot_id:
        raise ContractError("query snapshotId does not match the loaded snapshot")
    if profile_id is not None and query.profileId != profile_id:
        raise ContractError("query profileId does not match the loaded profile")
    if not isinstance(edge_objs, list):
        raise ContractError("edges must be a list")
    edges = tuple(parse_edge(e) for e in edge_objs)
    endpoints = {Endpoint(query.instanceRef, query.signalRef, query.selection)}
    endpoints.update(ep for edge in edges for ep in (edge.fromEndpoint, edge.toEndpoint))
    if len(endpoints) > query.nodeBudget:
        raise ContractError("endpoint count exceeds nodeBudget")
    if not query.includeControl and any(e.kind == "control" for e in edges):
        raise ContractError("control edge returned although includeControl is false")
    return StructuralPathResult(query, edges)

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
    # An unpacked element is a distinct selection, not a packed bit range.
    indexed = lambda value: isinstance(value, tuple) and len(value) == 2 and value[0] == "index"
    if indexed(here) or indexed(there) or indexed(selected):
        if indexed(here) and indexed(selected) and here != selected:
            return None
        exact = indexed(here) and indexed(selected) and indexed(there)
        return [there], certainty if exact else _worse(certainty, "conservative")
    if here is None or selected is None:
        return [there], _worse(certainty, "conservative")
    if not _overlap(selected, here):
        return None
    if edge.get("mappingUncertain"):
        # A connection segment is known, but its offsets cannot be translated
        # into both endpoints' declared coordinates.
        return [there], _worse(certainty, "conservative")
    segments = edge.get("bitMapping")
    if not segments:
        if there is None:
            return [None], _worse(certainty, "conservative")
        if here[1] - here[0] != there[1] - there[0]:
            # docs/75 gives no rule for mapping different widths without bitMapping: undecided, not guessed.
            return [there], _worse(certainty, "unknown")
        part = _overlap(selected, here)
        if bool(src.get("reversed")) != bool(dst.get("reversed")):
            return [(there[0] + here[1] - part[1], there[0] + here[1] - part[0])], certainty
        shift = there[0] - here[0]
        return [(part[0] + shift, part[1] + shift)], certainty
    if there is None:
        return [None], _worse(certainty, "conservative")
    out = []
    offsets = (here[1] - selected[1], here[1] - selected[0]) if src.get("reversed") else \
        (selected[0] - here[0], selected[1] - here[0])
    for seg in segments:
        s_off, t_off = (seg["sourceLsbOffset"], seg["targetLsbOffset"]) if direction == "down" else \
            (seg["targetLsbOffset"], seg["sourceLsbOffset"])
        length = seg["length"]
        mine = (s_off, s_off + length - 1)
        part = _overlap(offsets, mine)
        if not part:
            continue
        a, b = part[0] - mine[0], part[1] - mine[0]
        if seg.get("order") == "reverse":
            a, b = length - 1 - b, length - 1 - a
        lo, hi = t_off + a, t_off + b
        out.append((there[1] - hi, there[1] - lo) if dst.get("reversed") else
                   (there[0] + lo, there[0] + hi))
    return (out, certainty) if out else None


def build_index(edges):
    index = {"down": defaultdict(list), "up": defaultdict(list)}
    for edge in edges:
        f, t = edge["fromEndpoint"], edge["toEndpoint"]
        index["down"][(f["instanceRef"], f["signalRef"])].append(edge)
        index["up"][(t["instanceRef"], t["signalRef"])].append(edge)
    return index


def build_snapshot_index(snapshot):
    """Adapt the 89/92 reverse indexes without inferring instance ownership or wiring.

    The returned index is reusable for all queries against this immutable snapshot.
    Unresolvable references are reported separately.
    """
    snapshot = getattr(snapshot, "data", snapshot)
    nodes = snapshot.get("nodes", {})
    indexes = snapshot.get("indexes", {})
    if not isinstance(nodes, Mapping) or not isinstance(indexes, Mapping):
        raise ContractError("snapshot nodes and indexes must be objects")
    refs = set()
    for name in ("signalToDrivers", "signalToLoads"):
        for values in indexes.get(name, {}).values():
            refs.update(values)
    # The 89 driver/load index covers data, connect and control. Clock/reset
    # dependencies are explicit records and must not disappear from this view.
    refs.update(ref for ref, node in nodes.items()
                if node.get("kind") == "Dependency" and node.get("dependencyKind") in ("clock", "reset"))
    entries, unresolved = [], []

    def endpoint(ref):
        node = nodes.get(ref, {})
        if node.get("kind") == "Endpoint":
            inst, sig, sel = node.get("instanceRef"), node.get("portOrSignalRef"), node.get("selection", {})
        elif node.get("kind") in ("Signal", "Port") and nodes.get(node.get("ownerRef"), {}).get("kind") == "Instance":
            inst, sig, sel = node["ownerRef"], ref, {"kind": "whole"}
        else:
            return None
        if not inst or not sig:
            return None
        kind = sel.get("kind")
        left, right = sel.get("left"), sel.get("right")
        packed = kind == "packed_slice" and type(left) is int and type(right) is int
        index = sel.get("index")
        selected = (min(left, right), max(left, right)) if packed else \
            ("index", index) if kind == "unpacked_index" and type(index) is int else None
        return {"instanceRef": inst, "signalRef": sig,
                "range": selected, "reversed": packed and left < right,
                "dynamic": kind == "dynamic" or kind not in ("whole", "packed_slice", "unpacked_index")}

    for ref in sorted(refs):
        n = nodes.get(ref, {})
        kind = n.get("kind")
        pairs = []
        if kind == "Dependency":
            pairs.append((n.get("fromRef"), n.get("toRef"), n.get("dependencyKind"), []))
        elif kind == "Assignment":
            pairs.append((n.get("exprRef"), n.get("targetRef"), "data", []))
            pairs.extend((g, n.get("targetRef"), "control", []) for g in n.get("guardRefs", []))
        elif kind == "Connection":
            for source in n.get("sourceEndpoints", []):
                for target in n.get("targetEndpoints", []):
                    mapping = [{k: seg[k] for k in ("sourceLsbOffset", "targetLsbOffset", "length", "order")}
                               for seg in n.get("bitMapping", [])
                               if seg.get("sourceEndpointId") == source and seg.get("targetEndpointId") == target]
                    # Explicit mappings do not imply connections between every
                    # source/target pair in a concatenation.
                    if not n.get("bitMapping") or mapping:
                        pairs.append((source, target, "connect", mapping))
        else:
            unresolved.append(ref)
        for source, target, dep_kind, mapping in pairs:
            f, t = endpoint(source), endpoint(target)
            if f is None or t is None or dep_kind not in EDGE_KINDS:
                unresolved.append(ref)
                continue
            certainty = n.get("certainty") or ("conservative" if kind in ("Assignment", "Connection") else "unknown")
            if certainty not in CERTAINTIES:
                certainty = "unknown"
            if f["dynamic"] or t["dynamic"]:
                certainty = _worse(certainty, "conservative")
            process = nodes.get(n.get("processRef"), {})
            boundary = n.get("boundary") or ("ff" if kind == "Assignment" and process.get("processKind") == "ff" else None)
            entries.append({"dependencyRef": ref, "fromEndpoint": f, "toEndpoint": t,
                            "kind": dep_kind, "certainty": certainty, "bitMapping": mapping,
                            "guardRefs": n.get("guardRefs", []), "boundary": boundary,
                            "sourceSpans": n.get("sourceSpans", n.get("origin", {}).get("sourceSpans", []))})
    return {"snapshotId": snapshot.get("snapshotId"), "profileId": snapshot.get("profileId"),
            "index": build_index(entries), "unresolvedRefs": sorted(set(unresolved))}


def explore_snapshot(query_obj, indexed_snapshot, expand=()):
    """Run a version-checked query against a previously built 89/92 index."""
    query = parse_query(query_obj)
    if (query.snapshotId, query.profileId) != (indexed_snapshot["snapshotId"], indexed_snapshot["profileId"]):
        raise ContractError("query snapshot/profile does not match the indexed snapshot")
    rng, _ = _selection_range(query.selection)
    result = explore(indexed_snapshot["index"], {
        "instanceRef": query.instanceRef, "signalRef": query.signalRef, "selection": rng,
        "direction": "up" if query.direction == "upstream" else "down",
        "maxDepth": query.maxDepth, "nodeBudget": query.nodeBudget,
        "includeControl": query.includeControl, "stopAtSequential": query.stopAtSequential}, expand)
    return {**result, "snapshotId": query.snapshotId, "profileId": query.profileId,
            "unresolvedRefs": indexed_snapshot["unresolvedRefs"]}


def _selection_range(selection):
    """Contract selection -> (range, dynamic). Only packed_slice has a known bit range."""
    if selection.kind == "packed_slice":
        return (min(selection.msb, selection.lsb), max(selection.msb, selection.lsb)), False
    if selection.kind == "unpacked_index":
        return ("index", selection.index), False
    return None, selection.kind == "dynamic"


def _endpoint_dict(endpoint):
    rng, dynamic = _selection_range(endpoint.selection)
    return {"instanceRef": endpoint.instanceRef, "signalRef": endpoint.portOrSignalRef,
            "range": rng, "dynamic": dynamic,
            "reversed": endpoint.selection.kind == "packed_slice" and endpoint.selection.msb < endpoint.selection.lsb}


def edge_to_index_entry(edge):
    """PathEdge (contract form) -> the dict form build_index/explore consume."""
    return {"dependencyRef": edge.dependencyRef, "fromEndpoint": _endpoint_dict(edge.fromEndpoint),
            "toEndpoint": _endpoint_dict(edge.toEndpoint), "kind": edge.kind,
            "guardRefs": list(edge.guardRefs), "certainty": edge.certainty,
            "boundary": edge.boundary, "sourceSpans": list(edge.sourceSpans), "bitMapping": list(edge.bitMapping)}


def explore_contract(query_obj, edge_objs, *, snapshot_id, profile_id, expand=()):
    """Run explore from a SignalPathQuery and PathEdge objects (docs/75 6.1 contract form).

    snapshot_id/profile_id are the loaded ones; a query for another snapshot/profile is rejected.
    """
    query = parse_query(query_obj)
    if query.snapshotId != snapshot_id:
        raise ContractError("query snapshotId does not match the loaded snapshot")
    if query.profileId != profile_id:
        raise ContractError("query profileId does not match the loaded profile")
    if not isinstance(edge_objs, list):
        raise ContractError("edges must be a list")
    entries = [edge_to_index_entry(parse_edge(e)) for e in edge_objs]
    rng, _ = _selection_range(query.selection)
    result = explore(build_index(entries), {
        "instanceRef": query.instanceRef, "signalRef": query.signalRef, "selection": rng,
        "direction": "up" if query.direction == "upstream" else "down",
        "maxDepth": query.maxDepth, "nodeBudget": query.nodeBudget,
        "includeControl": query.includeControl, "stopAtSequential": query.stopAtSequential}, expand)
    return {**result, "snapshotId": query.snapshotId, "profileId": query.profileId}


def explore(index, query, expand=()):
    """Walk the reverse index from query; stop at FF/CDC unless the user expanded it.

    query: instanceRef, signalRef, selection ((lo, hi) or None), direction up/down/both,
    maxDepth, nodeBudget, includeControl, stopAtSequential.
    expand: dependencyRefs whose FF/CDC boundary the user chose to cross.
    """
    # docs/75 defines no default depth, budget or control inclusion, so they are not invented here.
    for field in ("direction", "maxDepth", "nodeBudget", "includeControl"):
        if field not in query:
            raise ValueError(f"{field} is required")
    directions = ("up", "down") if query["direction"] == "both" else (query["direction"],)
    for d in directions:
        if d not in ("up", "down"):
            raise ValueError("invalid direction")
    max_depth = query["maxDepth"]
    budget = query["nodeBudget"]
    if type(max_depth) is not int or type(budget) is not int or max_depth < 0 or budget < 1:
        raise ValueError("invalid limits")
    if type(query["includeControl"]) is not bool:
        raise ValueError("includeControl must be boolean")
    stop_seq = query.get("stopAtSequential", True)  # docs/75: stop at FF/CDC by default
    if type(stop_seq) is not bool:
        raise ValueError("stopAtSequential must be boolean")
    control = query["includeControl"]
    expand = set(expand)

    visited, counted, edges, frontier, cycles = set(), set(), [], [], []
    status, reason, scanned, halted = "ready", None, 0, False
    for direction in directions:
        start = (query["instanceRef"], query["signalRef"], query.get("selection"), direction)
        # The root is direction-specific and consumes the same shared budget
        # as discovered nodes, including when direction is "both".
        if start not in counted and len(counted) >= budget:
            status, reason = "partial", "nodeBudget"
            break
        queue = deque([(start, 0, "exact")])
        adjacency = defaultdict(list)
        visited.add(start)
        counted.add(start)
        while queue:
            current, depth, acc = queue.popleft()
            inst, sig, sel, _ = current
            for edge in index[direction].get((inst, sig), ()):
                if scanned >= MAX_SCANNED_EDGES:
                    status, reason, halted = "partial", "scanBudget", True
                    break
                scanned += 1
                kind = edge.get("kind")
                if kind is not None and kind not in EDGE_KINDS:
                    raise ValueError(f"invalid edge kind: {kind!r}")
                if kind in _CONTROL and not control:
                    continue
                mapped = _map_slice(edge, sel, direction)
                if mapped is None:
                    continue
                if depth >= max_depth:
                    if reason != "nodeBudget":
                        status, reason = "partial", "maxDepth"
                    continue
                if len(edges) >= MAX_RESULT_EDGES:
                    status, reason, halted = "partial", "edgeBudget", True
                    break
                targets, certainty = mapped
                certainty = _worse(acc, certainty)
                end = edge["toEndpoint"] if direction == "down" else edge["fromEndpoint"]
                record = {"dependencyRef": edge["dependencyRef"], "direction": direction,
                          "fromEndpoint": edge["fromEndpoint"], "toEndpoint": edge["toEndpoint"],
                          "kind": kind, "certainty": certainty,
                          "boundary": edge.get("boundary"),
                          "guardRefs": list(edge.get("guardRefs", ())),
                          "guardStatus": "condition_not_selection" if edge.get("guardRefs") else None,
                          "sourceSpans": edge.get("sourceSpans", [])}
                targets_as_nodes = [(end["instanceRef"], end["signalRef"], target, direction) for target in targets]
                if len(counted) + len(set(targets_as_nodes).difference(counted)) > budget:
                    status, reason = "partial", "nodeBudget"
                    break
                counted.update(targets_as_nodes)
                edges.append(record)
                boundary = edge.get("boundary")
                if stop_seq and boundary in _STOPS and edge["dependencyRef"] not in expand:
                    frontier.append({"dependencyRef": edge["dependencyRef"], "boundary": boundary,
                                     "direction": direction})
                    continue
                for target in targets:
                    node = (end["instanceRef"], end["signalRef"], target, direction)
                    adjacency[current].append((node, edge["dependencyRef"]))
                    if node in visited:
                        continue
                    visited.add(node)
                    queue.append((node, depth + 1, certainty))
            if reason == "nodeBudget" or halted:
                break
        # BFS discovery parents do not identify cycles spanning two branches.
        # An iterative DFS over the explored edges finds back edges in O(V+E).
        colors = {start: 1}
        stack = [(start, iter(adjacency[start]))]
        while stack:
            current, children = stack[-1]
            try:
                node, ref = next(children)
            except StopIteration:
                colors[current] = 2
                stack.pop()
                continue
            if colors.get(node) == 1:
                cycles.append({"dependencyRef": ref, "node": node[:3], "direction": direction})
            elif node not in colors:
                colors[node] = 1
                stack.append((node, iter(adjacency.get(node, ()))))
        if halted or reason == "nodeBudget":
            break
    return {"status": status, "reason": reason, "edges": edges, "frontier": frontier,
            "cycles": cycles, "visited": sorted(visited, key=repr), "scannedEdges": scanned}
