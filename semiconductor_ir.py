"""Semiconductor IR check, index and update pipeline (docs/89 section 8.5).

Nodes are plain dicts (8.2/8.3). The pipeline never invents rules the spec does
not state: unresolved facts stay unknown/unresolved and are reported, not guessed.
"""
import copy
import json
import threading
from hashlib import sha256
from types import MappingProxyType

KINDS = {
    "DesignUnit": ("name", "unitKind", "declarationRefs", "parameterRefs", "portRefs"),
    "Instance": ("parentRef", "pathSegments", "parameterBindings"),
    "Port": ("ownerRef", "name", "direction", "typeRef", "domainRefs"),
    "Signal": ("ownerRef", "name", "typeRef", "storageKind"),
    "Type": ("typeKind", "widthState", "signedness", "logicStates", "dimensions"),
    "Endpoint": ("instanceRef", "portOrSignalRef", "selection"),
    "Connection": ("sourceEndpoints", "targetEndpoints", "bitMapping", "conversion", "sourceSpans"),
    "Process": ("ownerRef", "processKind", "eventRefs", "assignmentRefs"),
    "Assignment": ("targetRef", "exprRef", "guardRefs", "updatePhase", "processRef"),
    "Domain": ("domainKind", "signalRef", "edge", "relationRefs"),
    "Operation": ("phaseRefs", "resourceRefs", "guardRefs", "effectRefs"),
    "Resource": ("ownerRef", "resourceKind", "identityKeys"),
    # the spec table names this field "kind", which collides with the node kind
    "Dependency": ("fromRef", "toRef", "dependencyKind", "certainty", "guardRefs"),
}
LAYERS = {"intent", "syntax", "elaborated", "evidence"}
QUALITY_RANK = {"complete": 0, "partial": 1, "unsupported": 2, "unresolved": 3}
DIRECTIONS = {"input", "output", "inout", "ref"}
STORAGE = {"net", "variable", "parameter"}
WIDTH_STATES = {"known", "unknown", "unsupported"}
SELECTIONS = {"whole", "packed_slice", "unpacked_index", "dynamic"}
DEP_KINDS = {"data", "control", "connect", "clock", "reset"}
CERTAINTY = {"conservative", "unknown"}
SPAN_LAYERS = {"syntax", "elaborated"}
SINGLE_REFS = {"parentRef", "definitionRef", "ownerRef", "typeRef", "instanceRef", "portOrSignalRef",
               "targetRef", "exprRef", "processRef", "signalRef", "fromRef", "toRef"}
LIST_REFS = {"declarationRefs", "parameterRefs", "portRefs", "domainRefs", "eventRefs", "assignmentRefs",
             "guardRefs", "relationRefs", "phaseRefs", "resourceRefs", "effectRefs",
             "sourceEndpoints", "targetEndpoints"}


def _ro(value):
    if isinstance(value, dict):
        return MappingProxyType({k: _ro(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_ro(v) for v in value)
    return value


def _plain(value):
    if isinstance(value, (dict, MappingProxyType)):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v) for v in value]
    return value


def _isint(v):
    return type(v) is int


def packed_width(dims):
    width = 1
    for d in dims:
        width *= abs(d["left"] - d["right"]) + 1
    return width


def normalize_slice(left, right, index_a, index_b):
    """Map declared indexes of packed dim [left:right] to LSB-based offsets (IR-D02)."""
    descending = left >= right

    def offset(i):
        return i - right if descending else right - i
    a, b = offset(index_a), offset(index_b)
    forward = (index_a >= index_b) == descending
    return {"lsbOffset": min(a, b), "length": abs(a - b) + 1, "order": "forward" if forward else "reverse",
            "declaredLeft": index_a, "declaredRight": index_b}


class Diag:
    __slots__ = ("code", "severity", "message", "nodeId", "quality")

    def __init__(self, code, message, node_id, severity="error", quality=None):
        self.code, self.message, self.nodeId, self.severity, self.quality = code, message, node_id, severity, quality


# ---- stage 1: format -------------------------------------------------------
def check_format(node, snapshot_id, profile_id):
    """Return error messages; non-empty means the node is quarantined."""
    if not isinstance(node, dict):
        return ["node is not an object"]
    errors, kind = [], node.get("kind")
    if not isinstance(node.get("id"), str) or not node.get("id"):
        errors.append("id must be a non-empty string")
    if kind not in KINDS:
        return errors + ["unknown kind: %s" % (kind,)]
    if node.get("layer") not in LAYERS:
        errors.append("layer must be one of intent/syntax/elaborated/evidence")
    if node.get("quality") not in QUALITY_RANK:
        errors.append("quality must be complete/partial/unsupported/unresolved")
    if node.get("layer") != "intent":
        if node.get("snapshotId") != snapshot_id:
            errors.append("snapshotId differs from the snapshot being built")
        if node.get("profileId") != profile_id:
            errors.append("profileId differs from the snapshot being built")
    if not isinstance(node.get("origin"), dict):
        errors.append("origin must be an object")
    if not isinstance(node.get("diagnosticRefs", []), list):
        errors.append("diagnosticRefs must be a list")
    for field in KINDS[kind]:
        if field not in node:
            errors.append("missing field: " + field)
    if errors:
        return errors
    for field in sorted(LIST_REFS & set(KINDS[kind])):
        if not isinstance(node[field], list) or not all(isinstance(x, str) for x in node[field]):
            errors.append("%s must be a list of ids" % field)
    if kind == "Instance":
        if node.get("definitionRef") is None and not node.get("unresolvedReason"):
            errors.append("Instance needs definitionRef or unresolvedReason")
        if not isinstance(node["pathSegments"], list) or not all(isinstance(x, str) for x in node["pathSegments"]):
            errors.append("pathSegments must be a list of strings")
        if not isinstance(node["parameterBindings"], dict):
            errors.append("parameterBindings must be an object")
    elif kind == "Port":
        if node["direction"] not in DIRECTIONS | {"unsupported"}:
            errors.append("invalid port direction")
        elif node["direction"] == "unsupported" and node["quality"] == "complete":
            errors.append("unsupported direction must not be complete")
    elif kind == "Signal" and node["storageKind"] not in STORAGE:
        errors.append("storageKind must be net/variable/parameter")
    elif kind == "Type":
        errors += _check_type(node)
    elif kind == "Endpoint":
        errors += _check_selection(node["selection"])
    elif kind == "Dependency":
        if node["dependencyKind"] not in DEP_KINDS:
            errors.append("invalid dependencyKind")
        if node["certainty"] is not None and node["certainty"] not in CERTAINTY:
            errors.append("invalid dependency certainty")
    return errors


def _check_type(node):
    state, dims = node["widthState"], node["dimensions"]
    if state not in WIDTH_STATES:
        return ["widthState must be known/unknown/unsupported"]
    if not isinstance(dims, dict):
        return ["dimensions must be an object"]
    packed = dims.get("packed", [])
    if not isinstance(packed, list) or not all(
            isinstance(d, dict) and _isint(d.get("left")) and _isint(d.get("right")) for d in packed):
        return ["packed dimensions need integer left/right"]
    errors = []
    for d in dims.get("unpacked", []):
        if not (isinstance(d, dict) and _isint(d.get("count")) and d["count"] > 0
                and d.get("direction") in ("up", "down")):
            errors.append("unpacked dimension needs positive count and direction")
    width = node.get("width")
    if state == "known":
        if not packed:
            errors.append("known width needs packed dimensions")
        elif width is not None and (not isinstance(width, str) or not width.isdigit()
                                    or int(width) != packed_width(packed)):
            errors.append("width must equal the decimal product of packed dimensions (0 is an error)")
    else:
        if width is not None:
            errors.append("unknown/unsupported width must be null (never 0)")
        if not node.get("widthReason"):
            errors.append("unknown/unsupported width needs widthReason")
    return errors


def _check_selection(sel):
    if not isinstance(sel, dict) or sel.get("kind") not in SELECTIONS:
        return ["selection.kind must be whole/packed_slice/unpacked_index/dynamic"]
    kind = sel["kind"]
    if kind == "packed_slice" and not (_isint(sel.get("left")) and _isint(sel.get("right"))):
        return ["packed_slice needs integer left/right"]
    if kind == "unpacked_index" and not _isint(sel.get("index")):
        return ["unpacked_index needs integer index"]
    if kind == "dynamic":
        if sel.get("certainty") not in CERTAINTY:
            return ["dynamic selection needs certainty conservative/unknown"]
        if ("low" in sel) != ("high" in sel) or any(k in sel and not _isint(sel[k]) for k in ("low", "high")):
            return ["dynamic candidate range needs integer low and high"]
    return []


# ---- stage 2: hierarchy ----------------------------------------------------
def hierarchy_cycles(nodes):
    """Instance ids on, or below, a parentRef cycle."""
    parent = {i: n.get("parentRef") for i, n in nodes.items() if n["kind"] == "Instance"}
    bad = set()
    for start in parent:
        seen, cur = [], start
        while cur in parent and cur not in seen:
            seen.append(cur)
            cur = parent[cur]
        if cur in seen:
            bad.update(seen[seen.index(cur):])
    changed = True
    while changed:
        changed = False
        for i, p in parent.items():
            if i not in bad and p in bad:
                bad.add(i)
                changed = True
    return bad


# ---- stages 2-4,6: per node reference-dependent checks ---------------------
def _refs(node):
    for field in sorted(SINGLE_REFS):
        if node.get(field) is not None:
            yield field, node[field]
    for field in sorted(LIST_REFS):
        for ref in node.get(field) or ():
            yield field, ref


def check_node(node, nodes, artifacts):
    out, nid, kind = [], node["id"], node["kind"]
    for field, ref in _refs(node):
        if ref not in nodes:
            out.append(Diag("IR-REF", "%s refers to a missing or quarantined node: %s" % (field, ref),
                            nid, quality="unresolved"))
    if kind == "Instance":
        out += _check_instance(node, nodes)
    if kind in ("Port", "Signal"):
        t = nodes.get(node["typeRef"])
        if t is not None and t["kind"] != "Type":
            out.append(Diag("IR-TYPE", "typeRef does not refer to a Type", nid, quality="unresolved"))
        elif t is not None and t["widthState"] != "known":
            out.append(Diag("IR-TYPE-WIDTH", "width is %s: %s" % (t["widthState"], t.get("widthReason")), nid,
                            "warning", "unsupported" if t["widthState"] == "unsupported" else "partial"))
    if kind == "Type" and node["widthState"] == "unsupported":
        out.append(Diag("IR-TYPE-WIDTH", "unsupported type: " + str(node.get("widthReason")), nid, "warning",
                        "unsupported"))
    if kind == "Endpoint":
        out += _check_endpoint(node, nodes)
    return out + _check_spans(node, artifacts)


def _check_instance(node, nodes):
    out, nid = [], node["id"]
    parent = node["parentRef"]
    if parent is not None and parent in nodes and nodes[parent]["kind"] != "Instance":
        out.append(Diag("IR-HIER", "parentRef does not refer to an Instance", nid, quality="unresolved"))
    ref = node.get("definitionRef")
    if ref is None:
        out.append(Diag("IR-DEF", "definition unresolved: " + node["unresolvedReason"], nid, "warning", "unresolved"))
        return out
    definition = nodes.get(ref)
    if definition is None:
        return out
    if definition["kind"] != "DesignUnit":
        return out + [Diag("IR-DEF", "definitionRef does not refer to a DesignUnit", nid, quality="unresolved")]
    declared = {nodes[r].get("name") for r in definition["parameterRefs"] if r in nodes}
    for name in sorted(node["parameterBindings"]):
        if name not in declared:
            out.append(Diag("IR-PARAM", "parameter binding is not declared by the definition: " + name, nid,
                            quality="unresolved"))
    return out


def _check_endpoint(node, nodes):
    out, nid, sel = [], node["id"], node["selection"]
    target = nodes.get(node["portOrSignalRef"])
    if target is None:
        return out
    if target["kind"] not in ("Port", "Signal"):
        return [Diag("IR-ENDPOINT", "portOrSignalRef must refer to a Port or Signal", nid, quality="unresolved")]
    inst = node["instanceRef"]
    if inst is not None and inst in nodes and nodes[inst]["kind"] != "Instance":
        out.append(Diag("IR-ENDPOINT", "instanceRef does not refer to an Instance", nid, quality="unresolved"))
    t = nodes.get(target["typeRef"])
    if t is None or t["kind"] != "Type" or sel["kind"] == "whole":
        return out
    packed, unpacked = t["dimensions"].get("packed", []), t["dimensions"].get("unpacked", [])
    if sel["kind"] == "unpacked_index":
        if not unpacked or not 0 <= sel["index"] < unpacked[0]["count"]:
            out.append(Diag("IR-SLICE", "unpacked index is out of range or the type has no unpacked dimension",
                            nid, quality="unresolved"))
        return out
    if t["widthState"] != "known" or len(packed) != 1:
        return out  # bounds not decidable: neither accepted nor rejected
    lo, hi = sorted((packed[0]["left"], packed[0]["right"]))
    pair = ((sel["left"], sel["right"]) if sel["kind"] == "packed_slice"
            else ((sel["low"], sel["high"]) if "low" in sel else ()))
    if any(not lo <= i <= hi for i in pair):
        out.append(Diag("IR-SLICE", "select is outside the declared packed range [%d:%d]"
                        % (packed[0]["left"], packed[0]["right"]), nid, quality="unresolved"))
    return out


def _spans_of(node):
    spans = node["origin"].get("sourceSpans")
    if spans is None and node["kind"] == "Connection":
        spans = node.get("sourceSpans")
    return spans or []


def _check_spans(node, artifacts):
    if node["layer"] not in SPAN_LAYERS:
        return []
    nid, spans = node["id"], _spans_of(node)
    if not spans:
        if node["origin"].get("generated") and node["origin"].get("generatedReason"):
            return []
        return [Diag("IR-SPAN", "no source span and not marked generated", nid, "warning", "partial")]
    out = []
    for span in spans:
        ok = (isinstance(span, dict) and isinstance(span.get("artifactId"), str)
              and _isint(span.get("start")) and _isint(span.get("end")) and 0 <= span["start"] <= span["end"])
        if not ok:
            out.append(Diag("IR-SPAN", "malformed source span", nid, quality="partial"))
        elif span["artifactId"] not in artifacts:
            out.append(Diag("IR-SPAN", "span artifact is not known: " + span["artifactId"], nid, quality="partial"))
        elif span["end"] > artifacts[span["artifactId"]]["length"]:
            out.append(Diag("IR-SPAN", "span exceeds artifact length", nid, quality="partial"))
    return out


# ---- stage 5: dependencies -------------------------------------------------
def _endpoint_key(nodes, ref):
    ep = nodes.get(ref)
    if ep is None or ep["kind"] != "Endpoint":
        return ref, None
    key = ep["portOrSignalRef"]
    if ep["instanceRef"]:
        key = ep["instanceRef"] + "/" + key
    sel = ep["selection"]
    return key, (sel["certainty"] if sel["kind"] == "dynamic" else None)


def _merge_certainty(*values):
    return "unknown" if "unknown" in values else ("conservative" if "conservative" in values else None)


def build_dependencies(nodes):
    """Edges (from, to, kind, certainty, via) plus assignments whose read set is unknown."""
    edges, opaque = set(), []
    for nid in sorted(nodes):
        n = nodes[nid]
        if n["kind"] == "Dependency":
            if n["fromRef"] in nodes and n["toRef"] in nodes:
                edges.add((n["fromRef"], n["toRef"], n["dependencyKind"], n["certainty"], nid))
        elif n["kind"] == "Connection":
            for s in n["sourceEndpoints"]:
                for t in n["targetEndpoints"]:
                    (sk, sc), (tk, tc) = _endpoint_key(nodes, s), _endpoint_key(nodes, t)
                    edges.add((sk, tk, "connect", _merge_certainty(sc, tc), nid))
        elif n["kind"] == "Assignment":
            tk, tc = _endpoint_key(nodes, n["targetRef"])
            expr = n["exprRef"]
            if expr in nodes and nodes[expr]["kind"] in ("Endpoint", "Port", "Signal"):
                ek, ec = _endpoint_key(nodes, expr)
                edges.add((ek, tk, "data", _merge_certainty(ec, tc), nid))
            else:
                opaque.append(nid)
            for g in n["guardRefs"]:
                gk, gc = _endpoint_key(nodes, g)
                edges.add((gk, tk, "control", _merge_certainty(gc, tc), nid))
    return sorted(edges, key=lambda e: tuple(str(x) for x in e)), sorted(opaque)


def find_sccs(edges):
    """Iterative Tarjan; returns cyclic components only (size>1 or self loop)."""
    graph, self_loop = {}, set()
    for a, b, *_ in edges:
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set())
        if a == b:
            self_loop.add(a)
    index, low, on, stack, result, counter = {}, {}, set(), [], [], [0]
    for root in sorted(graph):
        if root in index:
            continue
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        work = [(root, iter(sorted(graph[root])))]
        while work:
            v, it = work[-1]
            descended = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(sorted(graph[w]))))
                    descended = True
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            if descended:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1 or v in self_loop:
                    result.append(sorted(comp))
    return sorted(result)


def reachable(snapshot, start, kinds=None):
    """Forward dependency closure; a visited set guarantees termination on cycles."""
    adj = {}
    for a, b, k, *_ in snapshot["dependencies"]:
        if kinds is None or k in kinds:
            adj.setdefault(a, []).append(b)
    seen, todo = set(), [start]
    while todo:
        for nxt in adj.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return sorted(seen)


# ---- indexes ---------------------------------------------------------------
def build_indexes(nodes, edges):
    idx = {"definitionToInstances": {}, "instanceToPorts": {}, "signalToDrivers": {}, "signalToLoads": {},
           "artifactToNodes": {}, "spanToNodes": {}}

    def add(name, key, value):
        bucket = idx[name].setdefault(key, [])
        if value not in bucket:
            bucket.append(value)
    instances = {i: n for i, n in nodes.items() if n["kind"] == "Instance"}
    for nid in sorted(nodes):
        n = nodes[nid]
        if n["kind"] == "Instance":
            idx["instanceToPorts"].setdefault(nid, [])
            if n.get("definitionRef") in nodes:
                add("definitionToInstances", n["definitionRef"], nid)
        elif n["kind"] == "Port":
            for inst, node in instances.items():
                if n["ownerRef"] in (inst, node.get("definitionRef")):
                    add("instanceToPorts", inst, nid)
        for s in _spans_of(n):
            if isinstance(s, dict) and "artifactId" in s:
                add("artifactToNodes", s["artifactId"], nid)
                add("spanToNodes", "%s:%s-%s" % (s["artifactId"], s.get("start"), s.get("end")), nid)
    for a, b, kind, _cert, via in edges:
        if kind in ("data", "connect", "control"):
            add("signalToDrivers", b, via)
            add("signalToLoads", a, via)
    return {k: {key: sorted(v) for key, v in sorted(d.items())} for k, d in idx.items()}


# ---- orchestration ---------------------------------------------------------
def _worst(a, b):
    return a if QUALITY_RANK[a] >= QUALITY_RANK[b] else b


def _reverse_closure(nodes, seeds):
    referrers = {}
    for nid, n in nodes.items():
        for _, ref in _refs(n):
            referrers.setdefault(ref, set()).add(nid)
    seen, todo = set(seeds), list(seeds)
    while todo:
        for r in referrers.get(todo.pop(), ()):
            if r not in seen:
                seen.add(r)
                todo.append(r)
    return seen


def _analyse(raw, snapshot_id, profile_id, artifacts, cache=None, dirty=None):
    """Run every stage; ids outside `dirty` reuse cached per-node results."""
    cache = cache or {}

    def reusable(nid, kind):
        return dirty is not None and nid not in dirty and nid in cache.get(kind, {})
    counts = {}
    for entry in raw:
        nid = entry.get("id") if isinstance(entry, dict) else None
        counts[nid] = counts.get(nid, 0) + 1
    quarantined, valid, format_new = {}, {}, {}
    for entry in raw:
        nid = entry.get("id") if isinstance(entry, dict) else None
        errors = (cache["format"][nid] if reusable(nid, "format")
                  else check_format(entry, snapshot_id, profile_id))
        format_new[nid] = errors
        if counts[nid] > 1:
            errors = errors + ["duplicate id"]
        if errors:
            quarantined[str(nid)] = errors
        else:
            valid[nid] = entry
    for nid in hierarchy_cycles(valid):
        quarantined[nid] = ["hierarchy cycle"]
    for nid in quarantined:
        valid.pop(nid, None)
    diags = {nid: (cache["checks"][nid] if reusable(nid, "checks") else check_node(valid[nid], valid, artifacts))
             for nid in sorted(valid)}
    edges, opaque = build_dependencies(valid)
    sccs = find_sccs(edges)

    out, nodes_out = [], {}
    for qid, errors in sorted(quarantined.items()):
        code = "IR-HIER-CYCLE" if errors == ["hierarchy cycle"] else "IR-FORMAT"
        out.append({"id": "%s:%s:0" % (code, qid), "code": code, "severity": "error", "nodeId": qid,
                    "message": "; ".join(errors)})
    for nid in sorted(valid):
        quality = valid[nid]["quality"]
        if valid[nid]["kind"] == "Instance" and valid[nid].get("definitionRef") is None:
            quality = _worst(quality, "unresolved")
        for i, d in enumerate(diags[nid]):
            if d.quality:
                quality = _worst(quality, d.quality)
            out.append({"id": "%s:%s:%d" % (d.code, nid, i), "code": d.code, "severity": d.severity,
                        "nodeId": nid, "message": d.message})
        if nid in opaque:
            quality = _worst(quality, "partial")
            out.append({"id": "IR-DEP-OPAQUE:%s:0" % nid, "code": "IR-DEP-OPAQUE", "severity": "warning",
                        "nodeId": nid, "message": "read set of exprRef is not determinable; left unknown"})
        nodes_out[nid] = dict(valid[nid], quality=quality)
    for scc in sccs:
        out.append({"id": "IR-DEP-CYCLE:%s:0" % scc[0], "code": "IR-DEP-CYCLE", "severity": "info",
                    "nodeId": scc[0], "message": "dependency cycle kept as SCC: " + ", ".join(scc),
                    "affectedScope": scc})
    scope_cache = {}
    for d in out:
        if "affectedScope" not in d:
            nid = d["nodeId"]
            d["affectedScope"] = (scope_cache.setdefault(nid, sorted(_reverse_closure(valid, {nid})))
                                  if nid in valid else [nid])
    out.sort(key=lambda d: d["id"])
    degraded = [d for d in out if d["severity"] != "info"]
    scope = sorted({x for d in degraded for x in d["affectedScope"]} |
                   {nid for nid, n in nodes_out.items() if n["quality"] != "complete"})
    body = {"snapshotId": snapshot_id, "profileId": profile_id,
            "quality": "complete" if not scope and not degraded else "partial",
            "affectedScope": scope, "nodes": nodes_out,
            "quarantined": {k: list(v) for k, v in sorted(quarantined.items())},
            "diagnostics": out, "dependencies": [list(e) for e in edges], "dependencyCycles": sccs,
            "generatedNodes": sorted(n for n, v in nodes_out.items()
                                     if v["origin"].get("generated") and not _spans_of(v)),
            "indexes": build_indexes(nodes_out, edges)}
    return body, {"format": format_new, "checks": diags}


def canonical_digest(body):
    return sha256(json.dumps(_plain(body), sort_keys=True).encode("utf8")).hexdigest()


class Snapshot:
    """Read-only published result; private caches only serve incremental update."""

    def __init__(self, body, raw, artifacts, cache):
        self.data = _ro(body)
        self._raw, self._artifacts, self._cache = raw, artifacts, cache

    def __getitem__(self, key):
        return self.data[key]

    @property
    def digest(self):
        return canonical_digest(self.data)


def build_snapshot(nodes, snapshot_id, profile_id, artifacts=None):
    raw, artifacts = copy.deepcopy(list(nodes)), copy.deepcopy(artifacts or {})
    body, cache = _analyse(raw, snapshot_id, profile_id, artifacts)
    return Snapshot(body, raw, artifacts, cache)


def update_snapshot(old, upsert=(), remove=(), verify=True):
    """Re-analyse the dependency closure of changed ids; verify against a full analysis."""
    upsert = copy.deepcopy(list(upsert))
    changed = {n.get("id") for n in upsert if isinstance(n, dict)} | set(remove)
    raw = [n for n in old._raw if n.get("id") not in changed] + upsert
    both = {n["id"]: n for n in old._raw + raw if isinstance(n, dict) and isinstance(n.get("id"), str)
            and not isinstance(n.get("kind"), type(None))}
    dirty = _reverse_closure({k: v for k, v in both.items() if v.get("kind") in KINDS}, changed)
    body, cache = _analyse(raw, old["snapshotId"], old["profileId"], old._artifacts, old._cache, dirty)
    new = Snapshot(body, raw, old._artifacts, cache)
    if verify and build_snapshot(raw, old["snapshotId"], old["profileId"], old._artifacts).digest != new.digest:
        raise AssertionError("incremental result differs from full re-analysis")
    return new


class SnapshotStore:
    """Atomic publication: readers see the previous or the next complete snapshot only."""

    def __init__(self):
        self._lock, self._current = threading.Lock(), None

    def current(self):
        return self._current

    def publish(self, build):
        result = build()  # a failing build leaves the published snapshot untouched
        with self._lock:
            self._current = result
        return result
