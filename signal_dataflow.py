"""Typed contract for signal path queries and structural path edges (docs/75 6.1)."""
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


def parse_edge(obj):
    """Unknown certainty is accepted as-is; it is never upgraded to exact."""
    _exact(obj, EDGE_FIELDS, "PathEdge")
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
    return PathEdge(_text(obj["dependencyRef"], "dependencyRef"), from_ep, to_ep, obj["kind"], tuple(guards),
                    obj["certainty"], boundary, tuple(dict(s) for s in spans))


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
    if len(edge_objs) > query.nodeBudget:
        raise ContractError("edge count exceeds nodeBudget")
    edges = tuple(parse_edge(e) for e in edge_objs)
    if not query.includeControl and any(e.kind == "control" for e in edges):
        raise ContractError("control edge returned although includeControl is false")
    return StructuralPathResult(query, edges)
