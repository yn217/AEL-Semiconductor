"""Read-only structural projection of the existing elaboration result.

Only resolved port connections and enumerable process reads are projected.
The frontend does not provide complete process/CDC semantics, so omissions and
conservative selections are reported rather than inferred.
"""
import hashlib
import json
import re

import elaborated_design as design
from . import signal_dataflow as flow

MAX_PROJECTED_EDGES = 250_000
MAX_PROCESS_PAIRS = 2048

def _endpoint(instance, signal, selection=None, declared=None):
    return {"instanceRef": instance, "signalRef": signal,
            "range": (selection["low"], selection["high"]) if selection and selection.get("selection") == "packed_slice" else None,
            "reversed": bool(declared and type(declared.get("left")) is int and
                             type(declared.get("right")) is int and declared["left"] < declared["right"]),
            "dynamic": bool(selection and selection.get("selection") == "dynamic")}


def _connection_pairs(conn):
    """Use explicit endpoint mappings; a concatenation is not a Cartesian product."""
    sources, targets = conn.get("sourceEndpoints", []), conn.get("targetEndpoints", [])
    mapping = conn.get("bitMapping")
    if mapping is None:
        return [(sources[0], targets[0], None)] if len(sources) == len(targets) == 1 else []
    by_source = {e.get("endpointId"): e for e in sources if e.get("endpointId")}
    by_target = {e.get("endpointId"): e for e in targets if e.get("endpointId")}
    return [(by_source[s["sourceEndpointId"]], by_target[s["targetEndpointId"]], s)
            for s in mapping if s.get("sourceEndpointId") in by_source and s.get("targetEndpointId") in by_target]


def _relative_mapping(source, target, segment):
    """Translate declared indices only when both segment ranges are evidenced."""
    if not segment:
        return None
    length = segment.get("length")
    if type(length) is not int or length < 1 or segment.get("order") not in ("forward", "reverse"):
        return None
    offsets = []
    for endpoint, name in ((source, "sourceDeclaredRange"), (target, "targetDeclaredRange")):
        declared = segment.get(name)
        if endpoint.get("range") is None or not isinstance(declared, dict):
            return None
        left, right = declared.get("left"), declared.get("right")
        if type(left) is not int or type(right) is not int or abs(left - right) + 1 != length:
            return None
        lo, hi = endpoint["range"]
        if min(left, right) < lo or max(left, right) > hi:
            return None
        offsets.append(hi - right if endpoint.get("reversed") else right - lo)
    if min(offsets) < 0:
        return None
    return [dict(sourceLsbOffset=offsets[0], targetLsbOffset=offsets[1], length=length, order=segment["order"])]


def _expression_endpoints(instance, node):
    """Keep selection identity when enumerating process reads and writes."""
    if not node:
        return []
    if "signal" in node:
        ep = _endpoint(instance, node["signal"])
        if node.get("kind") in ("bit_select", "part_select"):
            ep["range"] = (node["low"], node["high"])
            match = re.search(r"\[\s*(-?\d+)\s*:\s*(-?\d+)\s*\]\s*$", node.get("text", ""))
            ep["reversed"] = bool(match and int(match[1]) < int(match[2]))
        return [ep]
    if node.get("reason") == "dynamic_index" and node.get("baseSignal"):
        return [dict(_endpoint(instance, node["baseSignal"]), dynamic=True)]
    result = []
    for child in [node.get("operand"), *node.get("parts", ())]:
        result.extend(_expression_endpoints(instance, child))
    unique = {}
    for ep in result:
        unique[(ep["signalRef"], ep["range"], ep["dynamic"], ep.get("reversed", False))] = ep
    return list(unique.values())


def project(result, snapshot_id, profile_id):
    if result.get("profileId") != profile_id:
        raise flow.ContractError("elaboration profile does not match snapshot")
    normalized = design.from_result(result)
    rows = {}
    for row in result.get("items", []):
        segments = [design.path_segment(s) for s in row.get("pathSegments", [])]
        if segments and None not in segments and row.get("active") is True:
            rows[design.instance_id(segments)] = (segments, row)
    by_path = {json.dumps(s, sort_keys=True): iid for iid, (s, _) in rows.items()}
    edges, endpoints, omitted, guard_labels = [], {}, [], {}
    projection_limited = False

    def add(ref, f, t, kind, guards=(), boundary=None, spans=(), mapping=None, uncertain=False):
        nonlocal projection_limited
        if len(edges) >= MAX_PROJECTED_EDGES:
            if not projection_limited:
                omitted.append("projection_edge_limit")
                projection_limited = True
            return
        if not f["signalRef"] or not t["signalRef"]:
            omitted.append(ref)
            return
        for ep in (f, t):
            endpoints[(ep["instanceRef"], ep["signalRef"])] = True
        edges.append(dict(dependencyRef=ref, fromEndpoint=f, toEndpoint=t, kind=kind,
                          guardRefs=list(guards), certainty="conservative", boundary=boundary, sourceSpans=list(spans),
                          bitMapping=mapping or [], mappingUncertain=uncertain))

    for iid, (segments, row) in rows.items():
        if len(edges) >= MAX_PROJECTED_EDGES:
            if not projection_limited:
                omitted.append("projection_edge_limit")
                projection_limited = True
            break
        parent = next((by_path[json.dumps(segments[:n], sort_keys=True)]
                       for n in range(len(segments)-1, 0, -1)
                       if json.dumps(segments[:n], sort_keys=True) in by_path), None)
        for number, conn in enumerate(normalized["connectionIR"].get(iid, [])):
            ref = f"{iid}:connection:{number}"
            if not parent or conn.get("direction") not in ("input", "output") or conn.get("certainty") == "unknown":
                omitted.append(ref)
                continue
            pairs = _connection_pairs(conn)
            if not pairs:
                omitted.append(ref)
            for part, (source, target, segment) in enumerate(pairs):
                if not source.get("portOrSignalRef") or not target.get("portOrSignalRef"):
                    omitted.append(ref)
                    continue
                if conn["direction"] == "input":
                    f = _endpoint(parent, source["portOrSignalRef"], source, (segment or {}).get("sourceDeclaredRange"))
                    t = _endpoint(iid, target["portOrSignalRef"], target, (segment or {}).get("targetDeclaredRange"))
                else:
                    f = _endpoint(iid, source["portOrSignalRef"], source, (segment or {}).get("sourceDeclaredRange"))
                    t = _endpoint(parent, target["portOrSignalRef"], target, (segment or {}).get("targetDeclaredRange"))
                mapped = _relative_mapping(f, t, segment)
                add(f"{ref}:{part}", f, t, "connect", mapping=mapped, uncertain=not bool(mapped))
        if row.get("connectionsTruncated") or "processes" not in row:
            omitted.append(iid + ":incomplete")
        for number, proc in enumerate(row.get("processes") or []):
            ref = f"{iid}:process:{number}"
            info = design.classify_process(proc)
            lhs, complete = design._reads(info.get("lhs"))
            rhs, rhs_complete = design._reads(info.get("rhs"))
            if not complete or not rhs_complete:
                omitted.append(ref)
            if not lhs or not rhs:
                continue
            if len(set(lhs)) * len(set(rhs)) > MAX_PROCESS_PAIRS:
                omitted.append(ref + ":pair_limit")
                continue
            guards = []
            for n, guard in enumerate(info.get("guards", [])):
                text = guard.get("text") or guard.get("selector", {}).get("text")
                if text:
                    gid = f"{ref}:guard:{n}"
                    guards.append(gid)
                    guard_labels[gid] = text
            spans = []
            for span in info.get("spans", {}).values():
                if span.get("artifactId") and type(span.get("start")) is int and type(span.get("end")) is int:
                    spans.append(dict(artifactId=span["artifactId"], start=span["start"], end=span["end"]))
            boundary = "ff" if proc.get("clock") and proc.get("kind") == "nba" else None
            source_eps = _expression_endpoints(iid, info.get("rhs"))
            target_eps = _expression_endpoints(iid, info.get("lhs"))
            if len(source_eps) * len(target_eps) > MAX_PROCESS_PAIRS:
                omitted.append(ref + ":pair_limit")
                continue
            complex_mapping = (len(source_eps) != 1 or len(target_eps) != 1 or
                               info.get("rhs", {}).get("kind") not in ("signal", "bit_select", "part_select") or
                               info.get("lhs", {}).get("kind") not in ("signal", "bit_select", "part_select"))
            for si, src in enumerate(source_eps):
                for ti, dst in enumerate(target_eps):
                    add(f"{ref}:data:{si}:{ti}", src, dst, "data", guards, boundary, spans, uncertain=complex_mapping)
            for role, kind in (("clock", "clock"), ("reset", "reset"), ("guard", "control")):
                item = proc.get(role)
                if not item or not item.get("text"):
                    continue
                expression = design.expression_ir(item["text"])
                names, known = design._reads(expression)
                if not known:
                    omitted.append(ref + ":" + role)
                role_eps = _expression_endpoints(iid, expression)
                if len(role_eps) * len(target_eps) > MAX_PROCESS_PAIRS:
                    omitted.append(ref + ":" + role + ":pair_limit")
                    continue
                for si, src in enumerate(role_eps):
                    for ti, dst in enumerate(target_eps):
                        add(f"{ref}:{role}:{si}:{ti}", src, dst, kind, guards, boundary, spans, uncertain=True)
    return dict(snapshotId=snapshot_id, profileId=profile_id, index=flow.build_index(edges),
                endpoints=sorted(endpoints), endpointSet=frozenset(endpoints), omitted=sorted(set(omitted)),
                projectionLimited=projection_limited,
                labels={iid: design.display_path(s) for iid, (s, _) in rows.items()}, guardLabels=guard_labels)


def endpoint_page(projected, search="", offset=0, limit=100):
    """Page the immutable endpoint inventory, including endpoints beyond the first view."""
    if (not isinstance(search, str) or len(search) > 128 or type(offset) is not int or offset < 0
            or type(limit) is not int or not 1 <= limit <= 500):
        raise ValueError("invalid endpoint page")
    needle = search.casefold().strip()
    endpoints = projected["endpoints"]
    labels = projected["labels"]
    if needle:
        total, page = 0, []
        for i, s in endpoints:
            if any(needle in value.casefold() for value in (i, s, labels.get(i, i))):
                if offset <= total < offset + limit:
                    page.append((i, s))
                total += 1
    else:
        total = len(endpoints)
        page = endpoints[offset:offset + limit]
    return dict(snapshotId=projected["snapshotId"], profileId=projected["profileId"],
                endpoints=[dict(instanceRef=i, signalRef=s, label=labels.get(i, i)) for i, s in page],
                total=total, offset=offset, nextOffset=offset + limit if offset + limit < total else None,
                omittedCount=len(projected["omitted"]))


def query(projected, request, expand=()):
    parsed = flow.parse_query(request)
    if (parsed.snapshotId, parsed.profileId) != (projected["snapshotId"], projected["profileId"]):
        raise flow.ContractError("snapshot/profile mismatch")
    if (parsed.instanceRef, parsed.signalRef) not in projected.get("endpointSet", projected["endpoints"]):
        raise flow.ContractError("endpoint not present in elaboration")
    selected, _ = flow._selection_range(parsed.selection)
    result = flow.explore(projected["index"], dict(instanceRef=parsed.instanceRef, signalRef=parsed.signalRef,
        selection=selected, direction="up" if parsed.direction == "upstream" else "down",
        maxDepth=parsed.maxDepth, nodeBudget=parsed.nodeBudget, includeControl=parsed.includeControl,
        stopAtSequential=parsed.stopAtSequential), expand)
    if projected.get("projectionLimited") and result["status"] == "ready":
        result.update(status="partial", reason="projectionBudget")
    # All displayed paths are structural. Unknown extraction coverage remains visible.
    return dict(result, snapshotId=parsed.snapshotId, profileId=parsed.profileId,
                resultType="structural", omittedCount=len(projected["omitted"]),
                guardLabels={g: projected["guardLabels"][g] for e in result["edges"] for g in e["guardRefs"]
                             if g in projected["guardLabels"]})
