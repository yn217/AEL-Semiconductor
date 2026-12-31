"""IP間インターフェース契約の解析規則 (docs/39 §7.2)。判定はCoreのみで行う。

Only structural RTL facts are reported by connections(); spec/SVA sides, direction and
compatibility stay "unknown" there because no reviewed contract data is supplied."""
from collections import OrderedDict

from hierarchy import _LITERAL, signal_parts

OK, MISMATCH, UNKNOWN = "ok", "mismatch", "unknown"


COMMON_FIELDS = ("profile", "snapshot", "revision", "lifecycle", "sourceAnchorRefs")


def _common(binding):
    return {k: binding[k] for k in COMMON_FIELDS if k in binding}


def _finding(binding, check, status, reason, **extra):
    return {"bindingRef": binding.get("id"), **_common(binding), "check": check, "status": status,
            "reason": reason, **extra}


SELECTIONS = ("whole", "packed_slice", "unpacked_index", "dynamic")
ADAPTER_FIELDS = ("packing", "byteEnable", "ordering")


def _slice_width(endpoint):
    sel = endpoint.get("selection")
    if sel is not None and sel not in SELECTIONS:
        return None
    s = endpoint.get("slice")
    if s is None and "low" in endpoint and "high" in endpoint:
        s = {"lsb": endpoint["low"], "msb": endpoint["high"]}
    if sel in ("dynamic", "unpacked_index", "packed_slice") and s is None:
        return None
    if s is not None:
        if not isinstance(s, dict):
            return None
        lo, hi = s.get("lsb"), s.get("msb")
        width = endpoint.get('width')
        if (type(width) is int and width > 0 and type(lo) is int and type(hi) is int
                and 0 <= lo < width and 0 <= hi < width):
            return abs(hi - lo) + 1
        return None
    w = endpoint.get("width")
    return w if type(w) is int and w > 0 else None


def _check_direction(b, p, c):
    normalize = {"input": "in", "output": "out"}
    pd, cd = (normalize.get(e.get("direction"), e.get("direction")) for e in (p, c))
    if pd not in ("in", "out", "inout") or cd not in ("in", "out", "inout"):
        return _finding(b, "direction", UNKNOWN, "direction_undefined")
    if "inout" in (pd, cd):
        return _finding(b, "direction", UNKNOWN, "direction_bidirectional_unspecified")
    if pd == "in" or cd == "out":
        return _finding(b, "direction", MISMATCH, "direction_reversed")
    return _finding(b, "direction", OK, "producer_drives_consumer")


def _check_width(b, p, c, adapters):
    pw, cw = _slice_width(p), _slice_width(c)
    if pw is None or cw is None:
        return _finding(b, "width", UNKNOWN, "width_unknown")
    if pw == cw:
        return _finding(b, "width", OK, "width_equal", producerWidth=pw, consumerWidth=cw)
    ref = b.get("adapterRef")
    if ref and ref in adapters:
        spec = adapters[ref]
        if not isinstance(spec, dict):
            return _finding(b, "width", UNKNOWN, "width_adapter_contract_unavailable",
                            adapterRef=ref, producerWidth=pw, consumerWidth=cw)
        missing = [f for f in ADAPTER_FIELDS if not spec.get(f)]
        if missing:
            return _finding(b, "width", MISMATCH, "width_adapter_contract_incomplete",
                            adapterRef=ref, missing=missing, producerWidth=pw, consumerWidth=cw)
        if not (spec.get("sourceAnchorRefs") or spec.get("anchorRef")):
            return _finding(b, "width", UNKNOWN, "width_adapter_source_anchor_missing",
                            adapterRef=ref, producerWidth=pw, consumerWidth=cw)
        if not _approved(spec):
            return _finding(b, "width", UNKNOWN, "width_adapter_unapproved",
                            adapterRef=ref, producerWidth=pw, consumerWidth=cw)
        scope = _scope_of(p)
        if None in scope or _scope_of(spec) != scope:
            return _finding(b, "width", UNKNOWN, "width_adapter_scope_unconfirmed",
                            adapterRef=ref, producerWidth=pw, consumerWidth=cw)
        return _finding(b, "width", OK, "width_conversion_contract", adapterRef=ref,
                        producerWidth=pw, consumerWidth=cw)
    reason = "adapter_not_found" if ref else "width_conversion_contract_missing"
    return _finding(b, "width", MISMATCH, reason, producerWidth=pw, consumerWidth=cw)


ORDERS = ("forward", "reverse")


def _legacy_span(v):
    if isinstance(v, dict):
        lo, hi = v.get("lsb"), v.get("msb")
    elif isinstance(v, (list, tuple)) and len(v) == 2:
        lo, hi = v
    else:
        raise ValueError("mapping_range_unknown")
    if type(lo) is not int or type(hi) is not int:
        raise ValueError("mapping_range_unknown")
    return lo, hi


def _segment(m):
    """One bitMapping segment as (producer span, consumer span, endpoint ids, order).

    Accepts docs/89 §8.4 segments (sourceLsbOffset/targetLsbOffset/length/order) and the
    legacy from/to and producerSlice/consumerSlice forms. Raises ValueError with a reason code."""
    if not isinstance(m, dict):
        raise ValueError("mapping_range_unknown")
    if "sourceLsbOffset" in m or "targetLsbOffset" in m or "length" in m:
        if m.get("order") not in ORDERS:
            raise ValueError("mapping_order_unknown")
        src, tgt, n = m.get("sourceLsbOffset"), m.get("targetLsbOffset"), m.get("length")
        if any(type(v) is not int for v in (src, tgt, n)) or min(src, tgt) < 0 or n < 1:
            raise ValueError("mapping_range_unknown")
        ids = (m.get("sourceEndpointId"), m.get("targetEndpointId"))
        return (src, src + n - 1), (tgt, tgt + n - 1), ids, m["order"]
    src = _legacy_span(m.get("from", m.get("producerSlice")))
    dst = _legacy_span(m.get("to", m.get("consumerSlice")))
    return src, dst, (None, None), "forward"


def _check_bits(b, p, c):
    mappings = b.get("bitMappings")
    if not mappings:
        return _finding(b, "bitMapping", UNKNOWN, "bit_mapping_missing")
    pw, cw = _slice_width(p), _slice_width(c)
    if pw is None or cw is None:
        return _finding(b, "bitMapping", UNKNOWN, "width_unknown")
    ranges, orders = [], set()
    for m in mappings:
        try:
            src, dst, ids, order = _segment(m)
        except ValueError as e:
            return _finding(b, "bitMapping", UNKNOWN, str(e))
        if ids[0] not in (None, p.get("id")) or ids[1] not in (None, c.get("id")):
            return _finding(b, "bitMapping", UNKNOWN, "mapping_endpoint_mismatch")
        ranges.append((src, dst))
        orders.add(order)
    for (flo, fhi), (tlo, thi) in ranges:
        if fhi < flo or thi < tlo or fhi - flo != thi - tlo:
            return _finding(b, "bitMapping", MISMATCH, "mapping_range_invalid")
        if flo < 0 or fhi >= pw or tlo < 0 or thi >= cw:
            return _finding(b, "bitMapping", MISMATCH, "mapping_out_of_range")
    for side, key in (("producer", 0), ("consumer", 1)):
        used = sorted(r[key] for r in ranges)
        for (_, ahi), (blo, _) in zip(used, used[1:]):
            if blo <= ahi:
                return _finding(b, "bitMapping", MISMATCH, "slice_overlap", side=side)
    pos = 0
    for lo, hi in sorted(r[1] for r in ranges):
        if lo > pos:
            return _finding(b, "bitMapping", MISMATCH, "consumer_slice_gap", firstGap=pos)
        pos = hi + 1
    if pos < cw:
        return _finding(b, "bitMapping", MISMATCH, "consumer_slice_gap", firstGap=pos)
    return _finding(b, "bitMapping", OK, "bits_fully_mapped", orders=sorted(orders))


def _check_domain(b, p, c, adapters=None):
    pd, cd = p.get("domainRefs"), c.get("domainRefs")
    if any(not isinstance(refs, (list, tuple, set)) or not refs or
           any(not isinstance(ref, str) or not ref.strip() or ref.lower() in ('unknown', 'unresolved', 'unspecified')
               for ref in refs) for refs in (pd, cd)):
        return _finding(b, "domain", UNKNOWN, "domain_unknown")
    if set(pd) == set(cd):
        return _finding(b, "domain", OK, "domain_equal")
    ref = b.get("adapterRef")
    spec = (adapters or {}).get(ref) if ref else None
    if isinstance(spec, dict) and spec.get("kind") == "cdc":
        if not _approved(spec) or not (spec.get("sourceAnchorRefs") or spec.get("anchorRef")):
            return _finding(b, "domain", UNKNOWN, "crossing_contract_unapproved_or_unanchored", adapterRef=ref)
        if None in _scope_of(p) or _scope_of(spec) != _scope_of(p) or _scope_of(c) != _scope_of(p):
            return _finding(b, "domain", UNKNOWN, "crossing_contract_scope_unconfirmed", adapterRef=ref)
        src, dst = spec.get("sourceDomainRefs"), spec.get("targetDomainRefs")
        if not isinstance(src, list) or not isinstance(dst, list) or not src or not dst:
            return _finding(b, "domain", UNKNOWN, "crossing_domains_undefined", adapterRef=ref)
        if set(src) != set(pd) or set(dst) != set(cd):
            return _finding(b, "domain", MISMATCH, "crossing_domains_differ", adapterRef=ref)
        return _finding(b, "domain", OK, "crossing_contract_declared", adapterRef=ref,
                        crossingSafetyVerified=False)
    return _finding(b, "domain", MISMATCH, "domain_differs", crossingContractRequired=True)


def _check_reset(b, p, c):
    """リセット仮定を両端で照合(極性・同期/非同期、resetRefs、resetActiveLow)。片側のみ/未記載は不明。"""
    fields = ("resetPolarity", "resetKind")
    vals = {f: (p.get(f), c.get(f)) for f in fields}
    allowed = {'resetPolarity': ('active_low', 'active_high'), 'resetKind': ('sync', 'async')}
    if any(value is not None and value not in allowed[field]
           for field, pair in vals.items() for value in pair):
        return _finding(b, 'reset', UNKNOWN, 'reset_assumption_unknown')
    has_fields = any(x is not None or y is not None for x, y in vals.values())
    diffs = [f for f, (x, y) in vals.items() if x is not None and y is not None and x != y]
    if diffs:
        return _finding(b, "reset", MISMATCH, "reset_assumption_differs", fields=diffs,
                        producer={f: vals[f][0] for f in fields},
                        consumer={f: vals[f][1] for f in fields})
    pr, cr = p.get("resetRefs"), c.get("resetRefs")
    if pr and cr and set(pr) != set(cr):
        return _finding(b, "reset", MISMATCH, "reset_differs")
    if bool(pr) != bool(cr):
        return _finding(b, "reset", UNKNOWN, "reset_reference_unknown")
    pa, ca = p.get("resetActiveLow"), c.get("resetActiveLow")
    if pa is not None and ca is not None and pa != ca:
        return _finding(b, "reset", MISMATCH, "reset_polarity_differs")
    if has_fields and any(x is None or y is None for x, y in vals.values()):
        return _finding(b, "reset", UNKNOWN, "reset_assumption_unknown")
    if not pr or not cr:
        if not has_fields:
            return _finding(b, "reset", UNKNOWN, "reset_unknown")
    elif pa is None or ca is None:
        return _finding(b, "reset", UNKNOWN, "reset_polarity_unknown")
    return _finding(b, "reset", OK, "reset_assumption_equal" if has_fields else "reset_equal")


def _check_dependency(b, p, c):
    unresolved = sorted({x for e in (p, c) for x in
                         set(e.get("dependencyRefs") or ()) - set(e.get("resolvedRefs") or ())})
    if unresolved:
        return _finding(b, "dependency", UNKNOWN, "dependency_unresolved", unresolved=unresolved)
    if any(e.get("dependencyRefs") is None for e in (p, c)):
        return _finding(b, "dependency", UNKNOWN, "dependency_inventory_unknown")
    return _finding(b, "dependency", OK, "dependencies_resolved")


def _source(endpoint):
    return {k: endpoint[k] for k in ("id", "instanceRef", "sourceAnchors", "sourceText")
            if k in endpoint}


def _check_profile(b, p, c, clauses):
    items = [b, p, c, *clauses]
    snaps = {x.get("snapshot", x.get("baseSnapshotId")) for x in items}
    profs = {x.get("profile", x.get("profileId")) for x in items}
    if None in snaps or None in profs:
        return _finding(b, "profile", UNKNOWN, "profile_or_snapshot_missing")
    if len(snaps) > 1 or len(profs) > 1:
        return _finding(b, "profile", UNKNOWN, "profile_or_snapshot_differs")
    return _finding(b, "profile", OK, "same_profile_and_snapshot")


def _check_protocol_version(b, p, c):
    pv, cv = p.get("protocolVersion"), c.get("protocolVersion")
    if pv is None or cv is None:
        return _finding(b, "protocolVersion", UNKNOWN, "protocol_version_unknown")
    if pv != cv:
        return _finding(b, "protocolVersion", MISMATCH, "protocol_version_differs",
                        producerVersion=pv, consumerVersion=cv)
    return _finding(b, "protocolVersion", OK, "protocol_version_equal")


def _check_handshake(b, p, c):
    """producerの完了規則とconsumerの受付規則の照合 (docs/39 §5, IF-AT-04)。"""
    completion, accept = p.get("completion"), c.get("accept")
    if completion is None or accept is None:
        return _finding(b, "handshake", UNKNOWN, "handshake_rule_unknown")
    if completion == "valid" and accept == "valid&&ready":
        return _finding(b, "handshake", MISMATCH, "producer_completes_on_valid_consumer_needs_ready",
                        completion=completion, accept=accept)
    if completion == accept and completion in ("valid", "valid&&ready"):
        return _finding(b, "handshake", OK, "handshake_rules_equal", completion=completion, accept=accept)
    return _finding(b, "handshake", UNKNOWN, "handshake_rule_pair_unspecified",
                    completion=completion, accept=accept)


def _scope_of(x):
    return (x.get("snapshot", x.get("baseSnapshotId")), x.get("profile", x.get("profileId")))


def _adapter_map(adapters):
    if isinstance(adapters, dict):
        return adapters
    out = {}
    for a in adapters or ():
        if isinstance(a, dict) and a.get("id") is not None:
            out[a["id"]] = a
        elif isinstance(a, str):
            out[a] = None
    return out


TIE_OFF_FIELDS = ("width", "value", "mode", "reservedBit", "activePolarity", "approvalRef")


def _check_tie_off(b):
    tie = b["tieOff"] if isinstance(b["tieOff"], dict) else {}
    missing = [f for f in TIE_OFF_FIELDS if tie.get(f) in (None, "")]
    if missing:
        return _finding(b, "tieOff", UNKNOWN, "tie_off_fields_missing", missing=missing)
    return _finding(b, "tieOff", OK, "tie_off_fields_present")


def _check_contract(b, p, c, clauses, solver_context=None):
    guarantees = [x for x in clauses if x.get("kind") == "guarantee"
                  and x.get("endpointRef") == p.get("id")]
    assumptions = [x for x in clauses if x.get("kind") == "assumption"
                   and x.get("endpointRef") == c.get("id")]
    if not guarantees or not assumptions:
        missing = [n for n, v in (("producerGuarantee", guarantees),
                                  ("consumerAssumption", assumptions)) if not v]
        return _finding(b, "contract", UNKNOWN, "clause_missing", missing=missing)
    scopes = {_scope_of(x) for x in (b, p, c, *guarantees, *assumptions)}
    if any(None in s for s in scopes):
        return _finding(b, "contract", UNKNOWN, "clause_scope_missing")
    if len(scopes) > 1:
        return _finding(b, "contract", UNKNOWN, "clause_scope_differs")
    if solver_context is not None:
        if len(guarantees) != 1 or len(assumptions) != 1:
            return _finding(b, 'contract', UNKNOWN, 'clause_composition_unspecified')
        checks = [compatibility(g, a, solver_context) for g in guarantees for a in assumptions]
        verdicts = {c['verdict'] for c in checks}
        status = MISMATCH if 'incompatible' in verdicts else UNKNOWN if UNKNOWN in verdicts else OK
        return _finding(b, 'contract', status, 'counterexample_search', checks=checks)
    # 対応式の充足は docs/91 の反例探索の担当。ここでは okにしない。
    return _finding(b, "contract", UNKNOWN, "pending_counterexample_search_doc91",
                    guarantees=[x.get("predicateRef") for x in guarantees],
                    assumptions=[x.get("predicateRef") for x in assumptions])


def evaluate_binding(binding, endpoints, clauses=(), adapters=(), solver_context=None):
    by_id = {e["id"]: e for e in endpoints}
    p, c = by_id.get(binding.get("producerRef")), by_id.get(binding.get("consumerRef"))
    if p is None or c is None:
        missing = [n for n, e in (("producer", p), ("consumer", c)) if e is None]
        reason = ("unconnected_declared"
                  if binding.get("unconnectedReason") or binding.get("tieOff") is not None
                  else "endpoint_unresolved")
        findings = [_finding(binding, "endpoint", UNKNOWN, reason, missing=missing)]
        if binding.get("tieOff") is not None:
            findings.append(_check_tie_off(binding))
        return {"bindingRef": binding.get("id"), "status": UNKNOWN, "findings": findings}
    clauses = [x for x in clauses if x.get("endpointRef") in (p["id"], c["id"])]
    findings = [_check_direction(binding, p, c),
                _check_width(binding, p, c, _adapter_map(adapters)),
                _check_bits(binding, p, c),
                _check_domain(binding, p, c, _adapter_map(adapters)),
                _check_reset(binding, p, c),
                _check_dependency(binding, p, c),
                _check_profile(binding, p, c, clauses),
                _check_protocol_version(binding, p, c),
                _check_handshake(binding, p, c),
                _check_contract(binding, p, c, clauses, solver_context)]
    states = {f["status"] for f in findings}
    status = MISMATCH if MISMATCH in states else UNKNOWN if UNKNOWN in states else OK
    return {"bindingRef": binding.get("id"), **_common(binding), "status": status, "findings": findings,
            "sources": {"producer": _source(p), "consumer": _source(c)}}


_WIDTH_CODES = {"width_conversion_contract_missing": "width_adapter_contract_missing"}


def check_binding(binding, producer, consumer, adapters=None):
    """Width/adapter findings as [{code, ...}]; empty means no finding."""
    f = _check_width(binding, producer, consumer, _adapter_map(adapters))
    if f["status"] == OK:
        return []
    return [{**f, "code": _WIDTH_CODES.get(f["reason"], f["reason"])}]


def _approved(clause):
    return clause.get("lifecycle", clause.get("reviewState")) == "approved"


def compatibility(guarantee, assumption, solver_context=None):
    """Domain-gated clause compatibility. Only identical predicates in a known same domain are
    'compatible'; any other predicate pair needs the docs/91 counterexample search (unknown)."""
    gd, ad = guarantee.get("domain"), assumption.get("domain")
    if not gd or not ad:
        return {"verdict": UNKNOWN, "basis": "domain_unknown"}
    if gd != ad:
        return {"verdict": "incompatible", "basis": "domain_differs", "crossingContractRequired": True}
    for key in ("snapshot", "profile"):
        if not guarantee.get(key) or guarantee.get(key) != assumption.get(key):
            return {"verdict": UNKNOWN, "basis": "profile_or_snapshot_unknown_or_differs"}
    if not guarantee.get("event") or guarantee.get("event") != assumption.get("event"):
        return {"verdict": UNKNOWN, "basis": "event_unknown_or_differs"}
    if solver_context is not None:
        for key in ('snapshot', 'profile', 'event'):
            if guarantee.get(key) != solver_context.get(key):
                return {"verdict": UNKNOWN, "basis": "context_mismatch_or_missing"}
        if not (_approved(guarantee) and _approved(assumption)):
            return {"verdict": UNKNOWN, "basis": "unapproved_clause"}
        expressions = solver_context.get('expressions', {})
        predicates = [expressions.get(c.get('predicateRef')) for c in (guarantee, assumption)]
        if not all(isinstance(p, str) and p for p in predicates) or not solver_context.get('variables'):
            return {"verdict": UNKNOWN, "basis": "predicate_or_domain_missing"}
        from bounded_solver import solve
        try:
            result = solve(dict(id='interface-compatibility', kind='inclusion',
                                variables=solver_context['variables'], queries=predicates,
                                domain=solver_context.get('domain', []),
                                assumptions=solver_context.get('assumptions', []),
                                maxAssignments=solver_context.get('resourceLimit', 10000),
                                timeoutMs=solver_context.get('timeoutMs', 1000)))
        except (TypeError, ValueError, KeyError):
            return {"verdict": UNKNOWN, "basis": "solver_input_invalid"}
        if result['assumptionStatus'] != 'consistent':
            return {"verdict": UNKNOWN, "basis": "legal_region_unconfirmed", "solver": result}
        verdict = {'sat': 'incompatible', 'unsat': 'compatible'}.get(result['status'], UNKNOWN)
        return {"verdict": verdict, "basis": "bounded_counterexample_search", "solver": result}
    if guarantee.get("predicate") and guarantee.get("predicate") == assumption.get("predicate"):
        if not (_approved(guarantee) and _approved(assumption)):
            return {"verdict": UNKNOWN, "basis": "unapproved_clause"}
        return {"verdict": "compatible", "basis": "identical_predicate"}
    return {"verdict": UNKNOWN, "basis": "pending_counterexample_search_doc91"}


def accepted_cycles(channel, rows):
    """Cycles where the provisional RV rule 'valid&&ready' holds (docs/39 IF-D01)."""
    if channel.get("accept") != "valid&&ready":
        raise ValueError("unsupported accept rule: %r" % channel.get("accept"))
    return [i for i, r in enumerate(rows) if r["valid"] and r["ready"]]


def check_stability(channel, rows):
    """Payload must hold while valid && !ready (docs/39 IF-D02)."""
    if channel.get("stability") != "payload_hold_while_valid_and_not_ready":
        raise ValueError("unsupported stability rule: %r" % channel.get("stability"))
    out = []
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        if prev["valid"] and not prev["ready"] and (not cur["valid"] or cur["payload"] != prev["payload"]):
            out.append({"code": "payload_changed_during_stall", "cycle": i,
                        "anchorRef": channel.get("anchorRef"), "channelRef": channel.get("id")})
    return out


def valid_only_completion_candidates(channel, rows):
    """Cycles where a producer declared to complete on valid alone presents valid without ready (docs/39 §5)."""
    if channel.get("completion") not in ("valid", "valid&&ready"):
        raise ValueError("unsupported completion rule: %r" % channel.get("completion"))
    if channel["completion"] != "valid":
        return []
    return [{"code": "valid_only_completion_race", "cycle": i, "kind": "race_candidate",
             "anchorRef": channel.get("anchorRef"), "channelRef": channel.get("id")}
            for i, r in enumerate(rows) if r["valid"] and not r["ready"]]


def _resolve(model):
    """Longest-instance-path match per connection side; same path on two instances is ambiguous."""
    by_path = {}
    for inst in model.get("instances", []):
        by_path.setdefault(inst["path"], []).append(inst)
    endpoints, findings = [], []
    for conn in model.get("connections", []):
        for side in ("from_", "to"):
            path = conn.get(side) or ""
            parts = path.split(".")
            match = next((".".join(parts[:n]) for n in range(len(parts) - 1, 0, -1)
                          if ".".join(parts[:n]) in by_path), None)
            if match is None:
                # a net directly under the top (<=2 components) is not an instance port
                if len(parts) > 2:
                    findings.append({"code": "unresolved_endpoint", "connectionId": conn["id"],
                                     "side": side, "path": path})
                continue
            candidates = by_path[match]
            if len(candidates) > 1:
                findings.append({"code": "ambiguous_instance_path", "connectionId": conn["id"],
                                 "side": side, "path": match,
                                 "instanceIds": sorted(i["id"] for i in candidates)})
                continue
            endpoints.append({"id": "%s:%s" % (conn["id"], side), "connectionId": conn["id"],
                              "side": side, "instanceId": candidates[0]["id"],
                              "port": path[len(match) + 1:]})
    return endpoints, findings


def resolve_endpoints(model):
    return _resolve(model)[0]


def resolve_endpoints_findings(model):
    return _resolve(model)[1]


def comb_loop_candidates(edges):
    """構造上の組合せ経路の循環を候補として返す。deadlockは判定しない。"""
    graph = {}
    for a, b in edges:
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set())
    index, low, stack, on, out, counter = {}, {}, [], set(), [], [0]

    def enter(v, work):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        work.append((v, iter(sorted(graph[v]))))

    for root in sorted(graph):
        if root in index:
            continue
        work = []
        enter(root, work)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    enter(w, work)
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    if len(comp) > 1 or v in graph[v]:
                        out.append(sorted(comp))
    return [{"kind": "comb_loop_candidate", "nodes": c, "deadlock": UNKNOWN,
             "evidence": "structural_only"} for c in sorted(out)]


def from_candidate_records(records):
    """Map docs/39 §7.1 candidate records (schema field names) to the analyze() input."""
    model = {"definitions": [], "channels": [], "endpoints": [], "bindings": [], "clauses": []}
    for r in records:
        scope = {"profile": r.get("profileId"), "snapshot": r.get("baseSnapshotId")}
        if r["kind"] == "InterfaceDefinition":
            model["definitions"].append({**r, **scope})
        elif r["kind"] == "Channel":
            model["channels"].append({**r, **scope})
        elif r["kind"] == "Endpoint":
            model["endpoints"].append({**r, **scope, "port": r["portRef"],
                                       "sourceAnchors": r["sourceAnchorRefs"]})
        elif r["kind"] == "Binding":
            model["bindings"].append({**r, **scope})
        elif r["kind"] == "Clause":
            model["clauses"].append({**r, **scope, "kind": r["clauseKind"],
                                     "predicate": r["predicateRef"], "event": r["eventRef"]})
    return model


def analyze(model):
    results =[evaluate_binding(b, model.get("endpoints", []), model.get("clauses", []),
                                model.get("adapters", []), model.get('solverContext')) for b in model.get("bindings", [])]
    return {"results": results,
            "combLoopCandidates": comb_loop_candidates(model.get("combEdges", []))}


def _endpoint(edge, port):
    return {"instance": edge["instance"], "module": edge["module"], "port": port["name"],
            "expression": port.get("expression"), "artifactId": edge.get("artifactId"),
            "resolution": edge.get("resolution"), "sourceAnchors": edge.get("sourceAnchors")}


def connections(hierarchy_page):
    """Group named instance port connections by the local net slice they share.

    Order follows the instantiation order of the parent module so the
    original hierarchy placement is preserved. Instances of the same module
    stay distinct because endpoints are keyed by instance name.
    """
    if hierarchy_page.get("status") != "available":
        return {"status": hierarchy_page.get("status", "unknown"), "items": [], "total": 0}
    nets = OrderedDict()
    skipped, unconnected, tie_offs = [], [], []
    for order, edge in enumerate(hierarchy_page["items"]):
        if edge["connectionMode"] != "named":
            skipped.append({"instance": edge["instance"], "reason": "unsupported connection form"})
            continue
        if edge["connectionCount"] > len(edge["connections"]):
            skipped.append({"instance": edge["instance"], "reason": "connection list truncated"})
        for port in edge["connections"]:
            expression = port.get("expression")
            parts = signal_parts(expression)
            if not parts:
                where = {"instance": edge["instance"], "port": port["name"]}
                if not isinstance(expression, str) or not expression.strip():
                    unconnected.append({**where, "reason": "no_expression"})
                elif _LITERAL.fullmatch(expression.strip()):
                    tie_offs.append({**where, "value": expression.strip()})
                else:
                    skipped.append({**where, "reason": "expression_unparsed"})
                continue
            for (name, low, high), _ in parts:
                nets.setdefault((name, low, high), []).append(
                    {**_endpoint(edge, port), "order": order})
    flagged = set()
    by_name = {}
    for key in nets:
        by_name.setdefault(key[0], []).append(key)
    for keys in by_name.values():
        for x, a in enumerate(keys):
            for b in keys[x + 1:]:
                if _overlaps(a, b):
                    flagged.update((a, b))
    context = {"snapshot": hierarchy_page.get("snapshot"), "profile": hierarchy_page.get("profile")}
    items = []
    for key, endpoints in nets.items():
        name, low, high = key
        if key in flagged and len({e["instance"] for e in endpoints}) >= 2:
            skipped.append({"net": name, "slice": None if low is None else [low, high],
                            "reason": "overlapping_slice"})
            continue
        if len({e["instance"] for e in endpoints}) < 2 or key in flagged:
            continue
        slice_text = name if low is None else f"{name}[{high}:{low}]"
        items.append({
            "id": f"{hierarchy_page['module']}:{slice_text}",
            "net": name, "slice": None if low is None else [low, high],
            "endpoints": endpoints,
            "context": context,
            "sides": {"rtl": "available", "spec": "unknown", "sva": "unknown"},
            "direction": "unknown", "compatibility": "unknown",
            "reason": "no reviewed producer/consumer contract",
        })
    # A terminal page alone cannot establish that endpoints from earlier pages were grouped.
    covered = hierarchy_page.get("start", 0) == 0 and hierarchy_page["total"] <= len(hierarchy_page["items"])
    return {"status": "available", "module": hierarchy_page["module"],
            "artifactId": hierarchy_page.get("artifactId"),
            "profile": hierarchy_page.get("profile"),
            "items": items, "total": len(items), "skipped": skipped,
            "unconnected": unconnected, "tieOffs": tie_offs,
            "complete": covered and not skipped}


def connection_catalog(fetch_page, limit=2000):
    """Group endpoints across contiguous hierarchy pages, bounded to limit instances."""
    items, first, total = [], None, None
    while len(items) < limit:
        page = fetch_page(len(items), min(100, limit - len(items)))
        if page.get("status") != "available":
            return connections(page) if first is None else dict(connections(dict(first, items=items)), complete=False)
        if first is None:
            first, total = page, page["total"]
        if (page.get("start", 0) != len(items) or page.get("total") != total or
                any(page.get(k) != first.get(k) for k in ("module", "artifactId", "snapshot", "profile"))):
            return dict(connections(dict(first, items=items)), complete=False)
        batch = page.get("items") or []
        if not batch:
            break
        items.extend(batch)
        if len(items) >= total:
            break
    if first is None:
        return dict(status="unknown", items=[], total=0, complete=False)
    return connections(dict(first, start=0, items=items, total=total))


def _overlaps(a, b):
    """Two packed slices of the same net that share a bit. Whole-net keys are not compared."""
    if a[0] != b[0] or a[1] is None or b[1] is None:
        return False
    return max(a[1], b[1]) <= min(a[2], b[2])
