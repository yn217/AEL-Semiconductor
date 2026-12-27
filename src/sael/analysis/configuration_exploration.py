"""Configuration combination exploration candidates (docs/44 section 9.3).

Candidates are derived only from declared legal domains, defaults, explicit
forbidden bindings and instance bindings. Predicates that cannot be evaluated
here yield legalStatus "unknown". Nothing is approved or verified here.
"""


def _int(value):
    return type(value) is int


def dependency_order(parameters):
    """Topological order of parameter ids; raises ValueError on unknown refs or a cycle."""
    from configuration_contract import dependency_order as order_graph
    specs = {p["id"]: p for p in parameters}
    if len(specs) != len(parameters):
        raise ValueError("Duplicate parameter id")
    graph = order_graph(specs)
    if graph["unresolvedRefs"]:
        raise ValueError("Unknown dependency reference: " + next(iter(graph["unresolvedRefs"])))
    if graph["status"] == "cycle":
        raise ValueError("Dependency cycle: " + " -> ".join(graph["cycle"]))
    return graph["order"]


def _non_pow2(low, high):
    value = max(low, 3)
    while value <= high:
        if value & (value - 1):
            return value
        value += 1
    return None


def explore(parameters, constraints=(), instances=(), obligations=(), evaluated=(), profile=None, snapshot=None):
    """Return candidates for registration into the 33-35 exploration plan.

    profile/snapshot are copied onto each candidate as given; None stays None (unknown).

    explorationStatus: "unexplored" (no evidence supplied), "explored"
    (candidate id in `evaluated`) or "not_applicable" (with notApplicableReason).
    """
    diagnostics, candidates = [], []
    params = {p["id"]: p for p in parameters}
    try:
        dependency_order(parameters)
        cyclic = False
    except ValueError as error:
        diagnostics.append(dict(code="invalid_dependency", message=str(error)))
        cyclic = True
    constraint_unknown = any(not isinstance(c.get("forbidden"), list) for c in constraints)

    def legal(bindings):
        unknown = False
        for key, value in bindings.items():
            if key not in params:
                unknown = True
                continue
            spec = params[key]
            domain = spec.get("legalDomain") or {}
            low, high = domain.get("min"), domain.get("max")
            if spec.get("typeRef") == "enable":
                if value not in (0, 1):
                    return "illegal"
                continue
            if not _int(value) or (low is not None and not _int(low)) or (high is not None and not _int(high)):
                unknown = True
                continue
            if low is None and high is None:
                unknown = True
            if (low is not None and value < low) or (high is not None and value > high):
                return "illegal"
        for c in constraints:
            for item in c.get("forbidden") or []:
                if not isinstance(item, dict):
                    unknown = True
                    continue
                if not item or any(k in bindings and bindings[k] != v for k, v in item.items()):
                    continue
                if all(k in bindings for k in item):
                    return "illegal"
                unknown = True
        return "unknown" if constraint_unknown or cyclic or unknown else "legal"

    def add(kind, subject, bindings, status=None, reason=None, **extra):
        cid = "cfg:%s:%s" % (subject, kind)
        item = dict(id=cid, kind=kind, subjectRef=subject, bindings=bindings,
                    profileId=profile, snapshotId=snapshot, legalStatus=status or legal(bindings), **extra)
        if reason:
            item.update(explorationStatus="not_applicable", notApplicableReason=reason)
        else:
            item["explorationStatus"] = "explored" if cid in evaluated else "unexplored"
        candidates.append(item)

    for p in parameters:
        key, domain = p["id"], p.get("legalDomain") or {}
        low, high, default = domain.get("min"), domain.get("max"), p.get("defaultValue")
        if p.get("typeRef") == "enable":
            add("enable", key, {key: 1})
            add("disable", key, {key: 0})
            continue
        for kind, bound in (("min", low), ("max", high)):
            if _int(bound):
                add(kind, key, {key: bound})
            else:
                add(kind, key, {}, "unknown", "unbounded_domain")
        if _int(default):
            add("default", key, {key: default})
        else:
            add("default", key, {}, "unknown", "default_undefined")
        if _int(low) and _int(high):
            value = _non_pow2(low, high)
            if value is None:
                add("non_power_of_two", key, {}, "unknown", "no_non_power_of_two_in_domain")
            else:
                add("non_power_of_two", key, {key: value})
            add("below_min", key, {key: low - 1}, "illegal")
            add("above_max", key, {key: high + 1}, "illegal")
        else:
            add("non_power_of_two", key, {}, "unknown", "unbounded_domain")
        if p.get("dependencyRefs") and not cyclic:
            for ref in p["dependencyRefs"]:
                dom = params[ref].get("legalDomain") or {}
                for kind, bound in (("dependency_min", dom.get("min")), ("dependency_max", dom.get("max"))):
                    if _int(bound):
                        # The dependent value is derived and is not computed here.
                        add(kind, key + "." + ref, {ref: bound}, derivedParameterRefs=[key])
                    else:
                        add(kind, key + "." + ref, {}, "unknown", "unbounded_domain")
    for c in constraints:
        for index, item in enumerate(c.get("forbidden") or []):
            add("forbidden_combination", "%s.%d" % (c["id"], index), dict(item), "illegal")
    by_definition = {}
    for inst in instances:
        by_definition.setdefault(inst["definitionRef"], []).append(inst)
    for definition, group in by_definition.items():
        distinct = {tuple(sorted(i.get("bindings", {}).items())) for i in group}
        refs = dict(instanceRefs=[i["id"] for i in group])
        if len(group) < 2:
            add("same_definition_instances", definition, {}, "unknown", "single_instance", **refs)
        elif len(distinct) < 2:
            add("same_definition_instances", definition, dict(group[0].get("bindings", {})),
                "unknown", "identical_bindings", **refs)
        else:
            add("same_definition_instances", definition, {}, "unknown", **refs,
                instanceBindings={i["id"]: dict(i.get("bindings", {})) for i in group})
    for item in candidates:
        refs = sorted(o["id"] for o in obligations
                      if item["subjectRef"].split(".")[0] in o.get("parameterRefs", [])
                      and (not o.get("candidateKinds") or item["kind"] in o["candidateKinds"]))
        item["obligationRefs"] = refs
        item["obligationStatus"] = "mapped" if refs else "unmapped"
    count = lambda s: sum(c["explorationStatus"] == s for c in candidates)
    return dict(candidates=candidates, diagnostics=diagnostics,
                summary=dict(total=len(candidates), unexplored=count("unexplored"),
                             explored=count("explored"), notApplicable=count("not_applicable")))
