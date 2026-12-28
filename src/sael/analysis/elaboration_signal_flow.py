"""Read-only structural projection of the existing elaboration result.

Only resolved port connections and enumerable process reads are projected.
The frontend does not provide complete process/CDC semantics, so omissions and
conservative selections are reported rather than inferred.
"""
import hashlib
import json

import elaborated_design as design
from . import signal_dataflow as flow


def _endpoint(instance, signal, selection=None):
    return {"instanceRef": instance, "signalRef": signal,
            "range": (selection["low"], selection["high"]) if selection and selection.get("selection") == "packed_slice" else None,
            "dynamic": bool(selection and selection.get("selection") == "dynamic")}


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

    def add(ref, f, t, kind, guards=(), boundary=None, spans=()):
        if not f["signalRef"] or not t["signalRef"]:
            omitted.append(ref)
            return
        for ep in (f, t):
            endpoints[(ep["instanceRef"], ep["signalRef"])] = True
        edges.append(dict(dependencyRef=ref, fromEndpoint=f, toEndpoint=t, kind=kind,
                          guardRefs=list(guards), certainty="conservative", boundary=boundary, sourceSpans=list(spans)))

    for iid, (segments, row) in rows.items():
        parent = next((by_path[json.dumps(segments[:n], sort_keys=True)]
                       for n in range(len(segments)-1, 0, -1)
                       if json.dumps(segments[:n], sort_keys=True) in by_path), None)
        for number, conn in enumerate(normalized["connectionIR"].get(iid, [])):
            ref = f"{iid}:connection:{number}"
            if not parent or conn.get("direction") not in ("input", "output") or conn.get("certainty") == "unknown":
                omitted.append(ref)
                continue
            for part, source in enumerate(conn.get("sourceEndpoints", [])):
                for target in conn.get("targetEndpoints", []):
                    if not source.get("portOrSignalRef") or not target.get("portOrSignalRef"):
                        continue
                    if conn["direction"] == "input":
                        f = _endpoint(parent, source["portOrSignalRef"], source)
                        t = _endpoint(iid, target["portOrSignalRef"], target)
                    else:
                        f = _endpoint(iid, source["portOrSignalRef"], source)
                        t = _endpoint(parent, target["portOrSignalRef"], target)
                    add(f"{ref}:{part}", f, t, "connect")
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
            for src in sorted(set(rhs)):
                for dst in sorted(set(lhs)):
                    add(f"{ref}:{src}:{dst}", _endpoint(iid, src), _endpoint(iid, dst), "data", guards, boundary, spans)
            for role, kind in (("clock", "clock"), ("reset", "reset"), ("guard", "control")):
                item = proc.get(role)
                if not item or not item.get("text"):
                    continue
                names, known = design._reads(design.expression_ir(item["text"]))
                if not known:
                    omitted.append(ref + ":" + role)
                for src in sorted(set(names)):
                    for dst in sorted(set(lhs)):
                        add(f"{ref}:{role}:{src}:{dst}", _endpoint(iid, src), _endpoint(iid, dst), kind, guards, boundary, spans)
    return dict(snapshotId=snapshot_id, profileId=profile_id, index=flow.build_index(edges),
                endpoints=sorted(endpoints), omitted=sorted(set(omitted)),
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
    if (parsed.instanceRef, parsed.signalRef) not in projected["endpoints"]:
        raise flow.ContractError("endpoint not present in elaboration")
    selected, _ = flow._selection_range(parsed.selection)
    result = flow.explore(projected["index"], dict(instanceRef=parsed.instanceRef, signalRef=parsed.signalRef,
        selection=selected, direction="up" if parsed.direction == "upstream" else "down",
        maxDepth=parsed.maxDepth, nodeBudget=parsed.nodeBudget, includeControl=parsed.includeControl,
        stopAtSequential=parsed.stopAtSequential), expand)
    # All displayed paths are structural. Unknown extraction coverage remains visible.
    return dict(result, snapshotId=parsed.snapshotId, profileId=parsed.profileId,
                resultType="structural", omittedCount=len(projected["omitted"]), guardLabels=projected["guardLabels"])
