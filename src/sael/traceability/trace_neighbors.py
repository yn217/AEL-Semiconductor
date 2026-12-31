"""Bounded one-hop trace pages over a published View. No inferred edges are created."""
from collections import defaultdict
import re

SCAN_LIMIT = 500
NODE_LIMIT = 100
EDGE_LIMIT = 100
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _source_index(view):
    with view.lock:
        cached = getattr(view, "_trace_source_index", None)
        if cached is not None:
            return cached
        owners = defaultdict(dict)
        for rid, record in view.records.items():
            if record.get("kind") == "Anchor":
                if record.get("artifact"):
                    owners[record["artifact"]][rid] = "entity"
                owners[rid][rid] = "entity"
            if record.get("kind") == "Requirement":
                for aid in record.get("sourceAnchors", []):
                    owners[rid][aid] = "entity"
        for trace in view.model.by_kind.get("Trace", []):
            if trace["id"] not in view.records or trace["id"] in view.denied:
                continue
            for endpoint in ("from", "to"):
                rid = trace[endpoint]["id"]
                for link in trace.get("anchors", []):
                    aid = link.get("anchorId")
                    if aid:
                        owners[rid].setdefault(aid, "trace")
        cached = {rid: sorted(anchors.items()) for rid, anchors in owners.items()}
        view._trace_source_index = cached
        return cached


def _node(view, endpoint):
    rid = endpoint["id"]
    record = view.records.get(rid, {})
    kind = record.get("artifactKind") or {
        "Requirement": "requirement", "VerificationPattern": "pattern",
        "EvidenceRun": "evidence", "VerificationObligation": "verification",
    }.get(record.get("kind"), "unknown")
    return dict(entityRef=endpoint, kind=kind, label=record.get("title") or record.get("path") or rid,
                quality="known" if record else "unknown")


def neighbors(view, params, offset=0, limit=100):
    """Return a page and the next raw index. A scan cap also bounds sparse filters."""
    if set(params) - {"snapshot", "profile", "entity", "field", "mode", "direction", "relations",
                      "states", "cursor", "limit"}:
        raise ValueError("Unknown trace neighbor parameter")
    rid, field = params.get("entity", ""), params.get("field")
    mode, direction = params.get("mode", "edges"), params.get("direction", "both")
    if (not _ID.fullmatch(rid) or field is not None and not _ID.fullmatch(field)
            or mode not in ("edges", "sources") or direction not in ("both", "out", "in")
            or type(offset) is not int or offset < 0 or not 1 <= limit <= 500):
        raise ValueError("Invalid trace neighbor query")
    if rid not in view.records or rid in view.denied:
        raise KeyError(rid)
    filters = {}
    for name in ("relations", "states"):
        raw = params.get(name)
        values = raw.split(",") if raw else []
        if len(values) > 32 or any(not _ID.fullmatch(v) for v in values):
            raise ValueError("Invalid trace filter")
        filters[name] = set(values)
    root = dict(id=rid)
    if field:
        root["fieldId"] = field
    root_key = (rid, field)
    result = dict(snapshotId=view.snapshot, profileId=view.model.profile, nodes=[_node(view, root)],
                  edges=[], sources=[], partial=False, remainingCandidates=0)
    if mode == "sources":
        ids = _source_index(view).get(rid, [])
        end = min(len(ids), offset + min(limit, EDGE_LIMIT))
        for aid, scope in ids[offset:end]:
            anchor = view.records.get(aid, {})
            if (aid not in view.model.resolved or aid in view.denied or anchor.get("artifact") in view.denied):
                continue
            snapshot = dict(anchor.get("snapshot") or {})
            span = view.model.anchor_spans.get(aid)
            if span is not None:
                snapshot["span"] = span
            result["sources"].append(dict(ownerId=rid, scope=scope, anchor=dict(id=aid, artifact=anchor.get("artifact"),
                valid=True, snapshot=snapshot)))
        result["remainingCandidates"] = max(0, len(ids) - end)
        result["partial"] = end < len(ids)
        return result, end if end < len(ids) else None
    outgoing = view.outgoing.get(rid, ()) if direction != "in" else ()
    incoming = view.incoming.get(rid, ()) if direction != "out" else ()
    total = len(outgoing) + len(incoming)
    if offset > total:
        raise ValueError("Invalid trace cursor")
    nodes = {root_key}
    pos, scanned = offset, 0
    while pos < total and scanned < SCAN_LIMIT and len(result["edges"]) < min(limit, EDGE_LIMIT):
        is_in = pos >= len(outgoing)
        trace = incoming[pos - len(outgoing)] if is_in else outgoing[pos]
        if trace["id"] in view.denied or any(trace[side]["id"] in view.denied for side in ("from", "to")):
            pos += 1
            scanned += 1
            continue
        # Self-loops appear in both indexes and are emitted once.
        if (is_in and direction == "both" and trace["from"]["id"] == rid and
                (not field or trace["from"].get("fieldId") == field)):
            pos += 1
            scanned += 1
            continue
        endpoint = trace["to" if is_in else "from"]
        state = view._state(trace)
        if ((field and endpoint.get("fieldId") != field) or
                (filters["relations"] and trace["relation"] not in filters["relations"]) or
                (filters["states"] and state not in filters["states"])):
            pos += 1
            scanned += 1
            continue
        endpoints = [trace["from"], trace["to"]]
        keys = [(e["id"], e.get("fieldId")) for e in endpoints]
        # Stop before consuming an edge whose endpoints would exceed the page budget.
        if len(nodes | set(keys)) > NODE_LIMIT:
            break
        for endpoint, key in zip(endpoints, keys):
            if key not in nodes:
                nodes.add(key)
                result["nodes"].append(_node(view, endpoint))
        result["edges"].append(dict(traceId=trace["id"], **{"from": trace["from"], "to": trace["to"]},
            relation=trace["relation"], role=trace.get("role") or "unknown",
            rationale=trace.get("rationale") or "", reviewState=state,
            resolutionState="resolved" if trace["id"] in view.model.valid_traces else
                "stale" if state == "stale" else "unknown", direct=True))
        pos += 1
        scanned += 1
    result["remainingCandidates"] = total - pos
    result["partial"] = pos < total
    return result, pos if pos < total else None
