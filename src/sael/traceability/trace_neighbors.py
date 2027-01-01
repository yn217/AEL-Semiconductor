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
        owners = defaultdict(list)
        for rid, record in view.records.items():
            if record.get("kind") == "Anchor":
                if record.get("artifact"):
                    owners[record["artifact"]].append((rid, "entity", None, None, None, "", None))
                owners[rid].append((rid, "entity", None, None, None, "", None))
            if record.get("kind") == "Requirement":
                for aid in record.get("sourceAnchors", []):
                    owners[rid].append((aid, "entity", None, None, None, "", None))
        for trace in view.model.by_kind.get("Trace", []):
            if trace["id"] not in view.records or trace["id"] in view.denied:
                continue
            for link in trace.get("anchors", []):
                aid = link.get("anchorId")
                if not aid:
                    continue
                # A selected edge can request its own ranges without mixing
                # ranges from other traces incident to either endpoint.
                entry = (aid, "trace", trace["id"], link.get("role"), link.get("order"),
                         trace.get("rationale") or "", None)
                owners[trace["id"]].append(entry)
                seen_endpoints = set()
                for endpoint in ("from", "to"):
                    rid = trace[endpoint]["id"]
                    field = trace[endpoint].get("fieldId")
                    if rid != trace["id"] and (rid, field) not in seen_endpoints:
                        owners[rid].append(entry if field is None else entry[:-1] + (field,))
                        seen_endpoints.add((rid, field))
        cached = {rid: sorted(anchors, key=lambda a: (a[1], a[2] or "", a[4] if a[4] is not None else -1, a[0]))
                  for rid, anchors in owners.items()}
        fields = defaultdict(list)
        for rid, anchors in cached.items():
            for anchor in anchors:
                if anchor[6] is not None:
                    fields[rid, anchor[6]].append(anchor)
        view._trace_source_field_index = fields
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
        source_index = _source_index(view)
        ids = (view._trace_source_field_index.get((rid, field), []) if field else source_index.get(rid, []))
        end = min(len(ids), offset + min(limit, EDGE_LIMIT))
        if offset > len(ids):
            raise ValueError("Invalid trace cursor")
        for aid, scope, trace_id, role, order, reason, endpoint_field in ids[offset:end]:
            anchor = view.records.get(aid, {})
            if aid in view.denied or anchor.get("artifact") in view.denied:
                continue
            snapshot = dict(anchor.get("snapshot") or {})
            span = view.model.anchor_spans.get(aid)
            valid = aid in view.model.resolved and span is not None
            if valid:
                snapshot["span"] = span
            else:
                snapshot.pop("span", None)
            result["sources"].append(dict(ownerId=rid, scope=scope, traceId=trace_id, role=role, order=order,
                rationale=reason, fieldId=endpoint_field, resolutionState="resolved" if valid else
                "ambiguous" if aid in getattr(view.model, "ambiguous_anchors", ()) else "unknown",
                anchor=dict(id=aid, artifact=anchor.get("artifact"), valid=valid, snapshot=snapshot)))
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
