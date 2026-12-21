"""Power-sequence analysis rules (docs/47 §9.2). CANDIDATE contract: docs/47 §9 is an unadopted extension proposal, so this
module is a library only and adds no schema/OpenAPI type.

Constraints come only from orderings the adopted spec states (`order`). No generic power-control sequence fills a gap:
a role with no event, an unordered pair, or an undeclared in-flight expectation is reported as `unknown`.
UPF evidence and power-aware measured evidence are kept as separate lists and never merged into one verdict.
"""

ROLES = ("isolation", "save", "clock_stop", "power_off", "power_good", "restore", "reset", "accept_resume")
IN_FLIGHT = ("drain", "abort", "retain")


def _label(item):
    return {key: item[key] for key in ("id", "anchorRef", "span") if key in item}


def extract_constraints(spec):
    """Stated ordering constraints between role-bearing events, plus findings for refs that cannot be resolved."""
    events = {e.get("id"): e for e in spec.get("events", []) if isinstance(e, dict)}
    constraints, findings = [], []
    for edge in spec.get("order", []):
        a, b = events.get(edge.get("before")), events.get(edge.get("after"))
        if a is None or b is None:
            findings.append(dict(code="UNRESOLVED_REF", before=edge.get("before"), after=edge.get("after"),
                                 **{k: edge[k] for k in ("anchorRef", "span") if k in edge}))
            continue
        role_a, role_b = a.get("role"), b.get("role")
        if role_a not in ROLES or role_b not in ROLES:
            findings.append(dict(code="UNKNOWN_ROLE", before=a["id"], after=b["id"]))
            continue
        constraints.append(dict(before=a["id"], after=b["id"], beforeRole=role_a, afterRole=role_b,
                                **{k: edge[k] for k in ("anchorRef", "span") if k in edge}))
    return constraints, findings


def find_cycles(constraints):
    """One representative cycle (list of event ids) per distinct node set; contradictory orders are never resolved."""
    graph = {}
    for c in constraints:
        graph.setdefault(c["before"], []).append(c["after"])
        graph.setdefault(c["after"], [])
    color, stack, cycles, seen = {}, [], [], set()

    def visit(node):
        color[node] = 1
        stack.append(node)
        for nxt in graph[node]:
            if color.get(nxt, 0) == 0:
                visit(nxt)
            elif color[nxt] == 1:
                cycle = stack[stack.index(nxt):]
                key = frozenset(cycle)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cycle + [nxt])
        stack.pop()
        color[node] = 2

    for node in graph:
        if color.get(node, 0) == 0:
            visit(node)
    return cycles


def in_flight_expectations(spec):
    """Per-transaction expectation; a missing/unknown value stays `unknown` (not defaulted to drain)."""
    out = []
    for item in spec.get("inFlight", []):
        expect = item.get("expect")
        out.append(dict(_label(item), expect=expect if expect in IN_FLIGHT else "unknown"))
    return out


def evidence_report(spec):
    """UPF and measured evidence stay separate; evidence from another snapshot/profile is stale, never current."""
    report = {}
    for kind in ("upf", "measured"):
        items = []
        for item in spec.get("evidence", {}).get(kind, []):
            stale = item.get("snapshot") != spec.get("snapshot") or item.get("profile") != spec.get("profile")
            items.append(dict(_label(item), status="stale" if stale else "current"))
        report[kind] = items
    return report


def analyze(spec):
    """status: conflict (cycle) > unknown (insufficient grounds) > determined. Roles without events are listed, not invented."""
    constraints, findings = extract_constraints(spec)
    cycles = find_cycles(constraints)
    present = {e.get("role") for e in spec.get("events", []) if isinstance(e, dict)}
    missing = [r for r in ROLES if r not in present]
    ordered = {c["beforeRole"] for c in constraints} | {c["afterRole"] for c in constraints}
    unordered = [r for r in ROLES if r in present and r not in ordered]
    flights = in_flight_expectations(spec)
    unknown = bool(missing or unordered or findings or not constraints or not flights
                   or any(f["expect"] == "unknown" for f in flights))
    status = "conflict" if cycles else "unknown" if unknown else "determined"
    return dict(status=status, constraints=constraints, cycles=cycles, findings=findings, missingRoles=missing, unorderedRoles=unordered,
                inFlight=flights, evidence=evidence_report(spec),
                snapshot=spec.get("snapshot"), profile=spec.get("profile"))
