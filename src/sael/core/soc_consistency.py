"""SoC consistency analysis rules (docs/54 section 9.2). Core-side judgement only.

Stage order is fixed. Missing evidence yields "unknown", never a guessed value.
A local (per-IP) PASS is never promoted to an SoC PASS by itself.
"""
from collections import Counter, defaultdict, deque

STAGES = ("ip_version", "hierarchy", "connection", "address",
          "domain", "interrupt", "transaction", "performance", "evidence")
VERDICTS = ("FAIL", "PARTIAL", "UNKNOWN", "PASS")
LIST_KEYS = ("ipBindings", "connectionRefs", "addressSpaceRefs", "domainRefs", "interruptRoutes",
             "performanceBudgets", "transactionRefs", "powerRefs")


def _finding(rule, stage, refs, cls, detail, anchors=(), deps=()):
    return {"ruleId": rule, "stage": stage, "affectedRefs": sorted(r for r in refs if r is not None),
            "sourceAnchors": list(anchors), "classification": cls,
            "dependencyRefs": list(deps), "detail": detail}


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _ip_version(c, out, partial):
    for b in c.get("ipBindings") or []:
        inst = b.get("instanceRef")
        if not b.get("definitionRef") or b.get("available") is False:
            partial.add(inst)
            out.append(_finding("ip.unavailable", "ip_version", [inst], "partial",
                                "IP definition not retrieved; result is partial"))
        elif not b.get("versionDigest"):
            out.append(_finding("ip.version_unknown", "ip_version", [inst], "unknown",
                                "versionDigest missing"))
        elif not b.get("profileRef"):
            out.append(_finding("ip.profile_unknown", "ip_version", [inst], "unknown",
                                "IP profileRef missing"))
        elif c.get("profileRef") and b["profileRef"] != c["profileRef"]:
            out.append(_finding("ip.profile_mismatch", "ip_version", [inst], "fail",
                                "IP profile differs from SoC profile"))


def _hierarchy(c, out):
    if not c.get("topRef"):
        out.append(_finding("hier.top_unknown", "hierarchy", [], "unknown", "topRef missing"))
    seen = set()
    for b in c.get("ipBindings") or []:
        i = b.get("instanceRef")
        if not i:
            out.append(_finding("hier.instance_unknown", "hierarchy", [], "unknown", "binding has no instanceRef"))
        elif i in seen:
            out.append(_finding("hier.duplicate_instance", "hierarchy", [i], "fail",
                                "instanceRef bound more than once"))
        seen.add(i)


def _end_contracts(c, e):
    refs = e.get("contractRefs")
    if refs:
        return set(refs)
    for b in c.get("ipBindings") or []:
        if b.get("instanceRef") == e.get("instanceRef") and b.get("contractRefs"):
            return set(b["contractRefs"])
    return None


def _connection(c, out, ctx):
    insts = {b.get("instanceRef") for b in c.get("ipBindings") or []}
    elab = ctx.get("elaboration")
    for k in c.get("connectionRefs") or []:
        ends = [k.get("from") or {}, k.get("to") or {}]
        refs = [k["id"]] + [e.get("instanceRef") for e in ends if e.get("instanceRef")]
        anchors = k.get("sourceAnchors") or ()
        if any(e.get("instanceRef") not in insts for e in ends):
            out.append(_finding("conn.dangling", "connection", refs, "fail",
                                "endpoint instance is not bound"))
            continue
        w = [_int(e.get("width")) for e in ends]
        if None in w:
            out.append(_finding("conn.width_unknown", "connection", refs, "unknown",
                                "port width missing on an endpoint"))
        elif w[0] != w[1]:
            out.append(_finding("conn.width_mismatch", "connection", refs, "fail",
                                f"width {w[0]} != {w[1]} (both IPs may be legal alone)", anchors))
        d =[e.get("direction") for e in ends]
        if d[0] not in ("out", "in", "inout") or d[1] not in ("out", "in", "inout"):
            out.append(_finding("conn.direction_unknown", "connection", refs, "unknown",
                                "port direction missing on an endpoint"))
        elif "inout" in d:
            out.append(_finding("conn.direction_unknown", "connection", refs, "unknown",
                                "inout direction is not checked"))
        elif d != ["out", "in"]:
            out.append(_finding("conn.direction_mismatch", "connection", refs, "fail",
                                f"direction {d[0]} -> {d[1]}; expected out -> in", anchors))
        dom_clock = {d_.get("instanceRef"): d_.get("clock") for d_ in c.get("domainRefs") or []}
        for kind, key in (("clock", "clockDomain"), ("reset", "resetDomain")):
            v = [e.get(key) or (dom_clock.get(e.get("instanceRef")) if kind == "clock" else None)
                 for e in ends]
            if not v[0] or not v[1]:
                out.append(_finding(f"conn.{kind}_domain_unknown", "connection", refs, "unknown",
                                    f"{kind} domain missing on an endpoint"))
            elif v[0] != v[1]:
                out.append(_finding(f"conn.{kind}_domain_mismatch", "connection", refs, "fail",
                                    f"{kind} domain {v[0]} != {v[1]}; crossing candidate", anchors))
        cr =[_end_contracts(c, e) for e in ends]
        if any(x is not None for x in cr):
            if None in cr:
                out.append(_finding("conn.contract_unknown", "connection", refs, "unknown",
                                    "contractRefs missing on one endpoint", anchors))
            elif not (cr[0] & cr[1]):
                out.append(_finding("conn.contract_mismatch", "connection", refs, "fail",
                                    "endpoints share no contractRef", anchors))
        else:
            out.append(_finding("conn.contract_unknown", "connection", refs, "unknown",
                                "endpoint contractRefs not stated", anchors))
        if elab is None:
            out.append(_finding("conn.elab_unknown", "connection", refs, "unknown",
                                "elaboration evidence not supplied", anchors))
        if elab is not None:
            ek = (elab.get("connections") or {}).get(k["id"])
            if not isinstance(ek, dict):
                out.append(_finding("conn.elab_unknown", "connection", refs, "unknown",
                                    "connection absent from elaboration result", anchors))
                continue
            ew = [_int((ek.get(s) or {}).get("width")) for s in ("from", "to")]
            end_diff = [f"{s}.{key}" for s, e in zip(("from", "to"), ends) for key in ("instanceRef", "direction")
                        if (ek.get(s) or {}).get(key) is not None and e.get(key) is not None
                        and ek[s][key] != e[key]]
            if None in ew or None in w:
                out.append(_finding("conn.elab_unknown", "connection", refs, "unknown",
                                    "width missing in elaboration or contract", anchors))
            elif ew != w or end_diff:
                out.append(_finding("conn.elab_mismatch", "connection", refs, "fail",
                                    f"elaboration differs: widths contract {w} vs elaboration {ew}; fields {end_diff}",
                                    anchors))
    declared = {k.get("id") for k in c.get("connectionRefs") or []}
    for key in sorted(set((elab or {}).get("connections") or {}) - declared):
        out.append(_finding("conn.elab_extra", "connection", [key], "unknown",
                            "elaboration connection not declared in contract"))


def _transaction(c, out):
    conns = {k.get("id") for k in c.get("connectionRefs") or []}
    insts = {b.get("instanceRef") for b in c.get("ipBindings") or []}
    for t in c.get("transactionRefs") or []:
        refs = [t.get("id")] + [t.get("initiator"), t.get("target")]
        refs = [r for r in refs if r]
        route = t.get("route")
        if not t.get("initiator") or not t.get("target") or not route:
            out.append(_finding("txn.undefined", "transaction", refs, "unknown",
                                "initiator/target/route undefined"))
            continue
        unknown_inst = [r for r in (t["initiator"], t["target"]) if r not in insts]
        if unknown_inst:
            out.append(_finding("txn.instance_dangling", "transaction", refs, "fail",
                                "initiator/target not a bound instance: " + ", ".join(map(str, unknown_inst))))
            continue
        missing = [r for r in route if r not in conns]
        if missing:
            out.append(_finding("txn.route_dangling", "transaction", refs + list(route), "fail",
                                "route uses undefined connection: " + ", ".join(map(str, missing))))


def _address(c, out):
    spans = []
    for a in c.get("addressSpaceRefs") or []:
        base, size = _int(a.get("base")), _int(a.get("size"))
        if base is None or size is None or size <= 0:
            out.append(_finding("addr.undefined", "address", [a.get("id"), a.get("instanceRef")],
                                "unknown", "base/size undefined or non-positive", a.get("sourceAnchors") or ()))
        else:
            spans.append((base, base + size, a))
    spans.sort(key=lambda s: (s[0], s[1]))
    for i, (b1, e1, a1) in enumerate(spans):
        for b2, e2, a2 in spans[i + 1:]:
            if b2 >= e1:
                break
            out.append(_finding("addr.overlap", "address",
                                [a1["id"], a2["id"], a1.get("instanceRef"), a2.get("instanceRef")],
                                "fail", f"overlap [{b2:#x},{min(e1, e2):#x})",
                                sorted(set(a1.get("sourceAnchors") or ()) | set(a2.get("sourceAnchors") or ()))))


def _domain(c, out, ctx=None):
    graph = defaultdict(set)
    owner = {}
    for d in c.get("domainRefs") or []:
        r = d.get("resetRef")
        if r:
            owner[r] = d.get("instanceRef")
            graph[r].update(d.get("after") or [])
        if not d.get("clock") and d.get("instanceRef"):
            out.append(_finding("dom.clock_unknown", "domain", [d["instanceRef"]], "unknown",
                                "clock domain missing"))
    for d in c.get("domainRefs") or []:
        for r in d.get("after") or []:
            if r not in owner:
                out.append(_finding("dom.reset_after_undefined", "domain", [d.get("instanceRef"), r], "fail",
                                    f"reset dependency {r} is not a defined resetRef"))
    state = {}

    def visit(n, path):
        state[n] = 1
        for m in sorted(graph.get(n, ())):
            if state.get(m) == 1:
                return path[path.index(m):] + [m] if m in path else [n, m]
            if m not in state:
                cyc = visit(m, path + [m])
                if cyc:
                    return cyc
        state[n] = 2
        return None
    for n in sorted(graph):
        if n not in state:
            cyc = visit(n, [n])
            if cyc:
                refs = set(cyc) | {owner.get(r) for r in cyc if owner.get(r)}
                out.append(_finding("dom.reset_order_conflict", "domain", refs, "fail",
                                    "reset order cycle: " + " -> ".join(cyc)))
                break
    # Required release ordering is supplied by the specification context.
    # An absent contract cannot establish a missing dependency.
    for reset, predecessors in sorted(((ctx or {}).get("requiredResetOrder") or {}).items()):
        for predecessor in sorted(predecessors):
            if predecessor not in graph.get(reset, set()):
                refs = [reset, predecessor] + [owner[r] for r in (reset, predecessor) if owner.get(r)]
                out.append(_finding("dom.reset_order_conflict", "domain", refs, "fail",
                                    f"required reset order missing: {predecessor} before {reset}"))
    for p in c.get("powerRefs") or []:
        if not p.get("domain"):
            out.append(_finding("dom.power_unknown", "domain", [p.get("id")], "unknown",
                                "power domain missing"))


def _interrupt(c, out):
    seen = {}
    for r in c.get("interruptRoutes") or []:
        tgt = (r.get("target"), r.get("line"))
        if None in tgt or not r.get("source"):
            out.append(_finding("irq.undefined", "interrupt", [r.get("id")], "unknown",
                                "route source/target/line undefined"))
            continue
        if tgt in seen:
            out.append(_finding("irq.conflict", "interrupt", [seen[tgt], r["id"], r["target"]],
                                "fail", f"line {tgt[1]} driven by two routes", r.get("sourceAnchors") or ()))
        else:
            seen[tgt] = r["id"]


def _performance(c, out):
    for p in c.get("performanceBudgets") or []:
        b, m = p.get("budget"), p.get("measured")
        if not isinstance(b, (int, float)) or not isinstance(m, (int, float)):
            out.append(_finding("perf.unknown", "performance", [p.get("id")], "unknown",
                                "budget or measurement missing"))
        elif m > b:
            out.append(_finding("perf.over_budget", "performance", [p.get("id")], "fail",
                                f"{m} > {b}"))


def _evidence(c, ctx, out):
    """Return (current_pass_count, local_pass_count). Stale records are not current."""
    current = local = 0
    for e in ctx.get("evidence") or []:
        if e.get("scope") in ("local", "ip"):
            local += 1
            continue
        scoped = (bool(ctx.get("snapshotId")) and bool(c.get("profileRef")) and bool(e.get("ref"))
                  and (not c.get("snapshotId") or c["snapshotId"] == ctx["snapshotId"])
                  and e.get("snapshotId") == ctx.get("snapshotId") and e.get("profileRef") == c.get("profileRef"))
        if not scoped:
            out.append(_finding("evid.stale", "evidence", [e.get("ref")], "stale",
                                "evidence identity missing or differs from current"))
        elif e.get("result") == "PASS":
            current += 1
        elif e.get("result") == "FAIL":
            out.append(_finding("evid.fail", "evidence", [e.get("ref")], "fail", "current SoC evidence failed"))
        else:
            out.append(_finding("evid.unknown", "evidence", [e.get("ref")], "unknown", "SoC evidence not judged"))
    for ref, res in sorted((ctx.get("localResults") or {}).items()):
        local += 1
        if res == "FAIL":
            out.append(_finding("local.fail", "evidence", [ref], "fail", "individual check failed"))
        elif res != "PASS":
            out.append(_finding("local.unknown", "evidence", [ref], "unknown", "individual check not judged"))
    for lc in ctx.get("localChecks") or []:
        local += 1
        res = lc.get("result")
        refs = list(lc.get("affectedRefs") or [])
        if res == "FAIL":
            out.append(_finding("local.fail", "evidence", refs, "fail",
                                f"individual check failed: {lc.get('module')}"))
        elif res != "PASS":
            out.append(_finding("local.unknown", "evidence", refs, "unknown",
                                f"individual check not judged: {lc.get('module')}"))
    return current, local


def dependency_closure(deps, changed):
    """deps: {ref: [refs it depends on]}. Returns changed refs plus transitive dependents."""
    rev = defaultdict(set)
    for r, ds in deps.items():
        for d in ds:
            rev[d].add(r)
    seen, q = set(changed), deque(changed)
    while q:
        for n in rev.get(q.popleft(), ()):
            if n not in seen:
                seen.add(n)
                q.append(n)
    return seen


def contract_dependencies(c):
    """Dependency map derived from the contract: connections/addresses depend on instances."""
    deps = {}
    for b in c.get("ipBindings") or []:
        deps[b["instanceRef"]] = []
    for k in c.get("connectionRefs") or []:
        deps[k["id"]] = [e["instanceRef"] for e in (k.get("from") or {}, k.get("to") or {})
                         if e.get("instanceRef")]
    for a in c.get("addressSpaceRefs") or []:
        deps[a["id"]] = [a["instanceRef"]] if a.get("instanceRef") else []
    for d in c.get("domainRefs") or []:
        if d.get("resetRef"):
            deps[d["resetRef"]] = ([d["instanceRef"]] if d.get("instanceRef") else []) + list(d.get("after") or [])
    for r in c.get("interruptRoutes") or []:
        deps[r["id"]] = [x for x in (r.get("source"), r.get("target")) if x]
    for t in c.get("transactionRefs") or []:
        deps[t["id"]] = [x for x in [t.get("initiator"), t.get("target")] + list(t.get("route") or []) if x]
    for p in c.get("powerRefs") or []:
        deps[p["id"]] = [p["domain"]] if p.get("domain") else []
    for p in c.get("performanceBudgets") or []:
        deps[p["id"]] = [p["instanceRef"]] if p.get("instanceRef") else []
    return deps


def analyze(contract, ctx=None):
    """Evaluate in fixed stage order; separate causes from derived impact."""
    ctx = ctx or {}
    if not isinstance(contract, dict) or not isinstance(ctx, dict):
        raise TypeError("contract and ctx must be mappings")
    for key in LIST_KEYS:
        v = contract.get(key)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, dict) for x in v)):
            raise TypeError(f"{key} must be a list of mappings")
    out, partial = [], set()
    # Missing segments are unexamined; an explicit empty list declares none.
    for key in LIST_KEYS:
        if key not in contract or contract[key] is None:
            out.append(_finding("data." + key + "_absent", "hierarchy", [], "unknown",
                                key + " was not supplied"))
    _ip_version(contract, out, partial)
    _hierarchy(contract, out)
    _connection(contract, out, ctx)
    _address(contract, out)
    _domain(contract, out, ctx)
    _interrupt(contract, out)
    _transaction(contract, out)
    _performance(contract, out)
    current, local = _evidence(contract, ctx, out)
    seen = Counter()
    for f in out:
        base = f"{f['ruleId']}@{'|'.join(f['affectedRefs'])}"
        seen[base] += 1
        f["id"] = base if seen[base] == 1 else f"{base}#{seen[base]}"

    order = {s: i for i, s in enumerate(STAGES)}
    cause_by_inst = {}
    for f in out:
        if f["classification"] in ("fail", "partial"):
            for r in f["affectedRefs"]:
                cause_by_inst.setdefault(r, f)
    for f in out:
        if f["classification"] not in ("fail", "unknown"):
            continue
        upstream = [cause_by_inst[r] for r in f["affectedRefs"] if r in cause_by_inst
                    and cause_by_inst[r] is not f
                    and order[cause_by_inst[r]["stage"]] < order[f["stage"]]]
        if upstream:
            f["classification"] = "derived"
            f["dependencyRefs"] = sorted({u["id"] for u in upstream})

    cls = {f["classification"] for f in out}
    if "fail" in cls:
        verdict = "FAIL"
    elif partial or "partial" in cls:
        verdict = "PARTIAL"
    elif "unknown" in cls or "stale" in cls or not (contract.get("ipBindings")):
        verdict = "UNKNOWN"
    elif current == 0:
        verdict = "UNKNOWN"
    else:
        verdict = "PASS"
    return {"snapshotId": ctx.get("snapshotId"), "profileRef": contract.get("profileRef"),
            "stages": list(STAGES), "findings": out, "partialInstances": sorted(partial),
            "verdict": verdict,
            "verdictPrecedenceNote": "FAIL>PARTIAL>UNKNOWN precedence is an implementation choice; docs/54 does not specify it",
            "promotionNote": ("local PASS only; not promoted to SoC PASS" if local and verdict != "PASS" else
                              "stale evidence is not promoted to SoC PASS" if "stale" in cls else "")}


def reevaluate(contract, ctx, changed):
    """Re-run analysis and report which findings/refs fall in the change closure."""
    closure = dependency_closure(contract_dependencies(contract), set(changed))
    ctx = dict(ctx or {})
    hit = {e.get("ref") for e in ctx.get("evidence") or []
           if closure and (e.get("dependsOn") is None or closure & set(e["dependsOn"]))}
    ctx["evidence"] = [dict(e, snapshotId=None) if e.get("ref") in hit else e
                       for e in ctx.get("evidence") or []]
    result = analyze(contract, ctx)
    result["staleRefs"] = sorted(closure)
    result["findings"] = [f for f in result["findings"]
                          if closure & (set(f["affectedRefs"]) | set(f["dependencyRefs"]))
                          or (f["ruleId"] == "evid.stale" and set(f["affectedRefs"]) & hit)]
    return result
