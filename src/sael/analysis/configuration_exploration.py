"""Configuration combination exploration candidates (docs/44 section 9.3).

Candidates are derived only from declared legal domains, defaults, explicit
forbidden bindings and instance bindings. Predicates that cannot be evaluated
here, derived values and partial bindings yield legalStatus "unknown". Nothing
is approved or verified here.
"""
import hashlib
import json
import re

UNDETERMINED = {"unbounded_domain", "default_undefined", "dependent_value_not_evaluated", "predicate_not_evaluated",
                "instance_bindings_undefined"}


def _int(value):
    return type(value) is int


def _derived(spec):
    return "derivedExpr" in spec or spec.get("derivedExprRef") is not None


def _enable(spec):
    return spec.get("typeRef") == "enable" or spec.get("type") == "Bool"


def _view(spec):
    """Bounds and default of a parameter; undecidable values are None."""
    from configuration_contract import _candidate
    domain = spec.get("legalDomain") or {}
    if isinstance(domain, dict) and "type" in domain:
        normal, _ = _candidate(spec)
        if normal is None:
            return dict(low=None, high=None, default=None)
        return dict(low=normal.get("minimum"), high=normal.get("maximum"), default=normal.get("default"))
    return dict(low=domain.get("min"), high=domain.get("max"), default=spec.get("defaultValue"))


def candidate_digest(item):
    keys = ("id", "kind", "subjectRef", "bindings", "legalStatus", "parameterStatus", "profileId", "snapshotId",
            "instanceScope", "sourceAnchor")
    payload = json.dumps({k: item.get(k) for k in keys}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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

    explorationStatus: "unexplored", "explored", "stale" (evaluated with a different candidate digest,
    only when `evaluated` maps id to digest), "undetermined" (undeterminedReason: the evidence is missing)
    or "not_applicable" (notApplicableReason: the domain shows it cannot apply).
    """
    for p in parameters:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            raise ValueError("Parameter id must be a string")
    for c in constraints:
        if not isinstance(c, dict) or not isinstance(c.get("id"), str):
            raise ValueError("Constraint id must be a string")
    diagnostics, candidates = [], []
    params = {p["id"]: p for p in parameters}
    views = {p["id"]: _view(p) for p in parameters}
    try:
        dependency_order(parameters)
        cyclic = False
    except ValueError as error:
        diagnostics.append(dict(code="invalid_dependency", message=str(error)))
        cyclic = True
    constraint_unknown = any(not isinstance(c.get("forbidden"), list) or
                             any(not isinstance(item, dict) or not item for item in c["forbidden"])
                             for c in constraints)

    def derived(key):
        return key in params and _derived(params[key])

    def expression_refs(spec):
        expr = spec.get("derivedExpr")
        if not isinstance(expr, str):
            return []
        names = dict.fromkeys(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expr))
        return [n for n in names if n in params and n != spec["id"]]

    def legal(bindings, *, complete=True):
        unknown = False
        for key, value in bindings.items():
            if key not in params or derived(key):
                unknown = True
                continue
            spec = params[key]
            if _enable(spec):
                if not _int(value):
                    unknown = True
                    continue
                if value not in (0, 1):
                    return "illegal"
                if "legalDomain" not in spec:
                    unknown = True
                continue
            low, high = views[key]["low"], views[key]["high"]
            if not _int(value) or (low is not None and not _int(low)) or (high is not None and not _int(high)):
                unknown = True
                continue
            if low is None and high is None:
                unknown = True
            if (low is not None and value < low) or (high is not None and value > high):
                return "illegal"
        for c in constraints:
            forbidden = c.get("forbidden")
            for item in forbidden if isinstance(forbidden, list) else []:
                if not isinstance(item, dict) or not item:
                    unknown = True
                    continue
                if not item or any(k in bindings and bindings[k] != v for k, v in item.items()):
                    continue
                if all(k in bindings for k in item):
                    return "illegal"
                unknown = True
        if complete and set(params) - set(bindings):
            unknown = True
        return "unknown" if constraint_unknown or cyclic or unknown else "legal"

    def add(kind, subject, bindings, status=None, reason=None, scope=None, **extra):
        cid = "cfg:%s:%s" % (subject, kind)
        scope = scope or {}
        if status == "illegal" and any(derived(k) for k in bindings):
            status = "unknown"
        item = dict(id=cid, kind=kind, subjectRef=subject, bindings=bindings,
                    profileId=profile, snapshotId=snapshot, approvalState="unapproved",
                    instanceScope=scope.get("instanceScope"), sourceAnchor=scope.get("sourceAnchor"),
                    legalStatus=status or legal(bindings),
                    parameterStatus=legal(bindings, complete=False) if bindings else "unknown", **extra)
        if reason in UNDETERMINED:
            item.update(explorationStatus="undetermined", undeterminedReason=reason)
        elif reason:
            item.update(explorationStatus="not_applicable", notApplicableReason=reason)
        elif not profile or not snapshot or cid not in evaluated or not isinstance(evaluated, dict):
            item["explorationStatus"] = "unexplored"
        elif evaluated[cid] != candidate_digest(item):
            item["explorationStatus"] = "stale"
        else:
            item["explorationStatus"] = "explored"
        item["applicabilityStatus"] = "not_applicable" if reason and reason not in UNDETERMINED else "unknown"
        item["reachabilityStatus"] = "unknown"
        item["expectationStatus"] = "defined" if item["parameterStatus"] in ("legal", "illegal") else "unknown"
        item["evidenceStatus"] = "none"
        candidates.append(item)

    for p in parameters:
        key = p["id"]
        view = views[key]
        low, high, default = view["low"], view["high"], view["default"]
        if _enable(p):
            add("enable", key, {key: 1}, scope=p)
            add("disable", key, {key: 0}, scope=p)
            continue
        for kind, bound in (("min", low), ("max", high)):
            if _int(bound):
                add(kind, key, {key: bound}, scope=p)
            else:
                add(kind, key, {}, "unknown", "unbounded_domain", scope=p)
        if _int(default):
            add("default", key, {key: default}, scope=p)
        else:
            add("default", key, {}, "unknown", "default_undefined", scope=p)
        if _int(low) and _int(high):
            value = _non_pow2(low, high)
            if value is None:
                add("non_power_of_two", key, {}, "unknown", "no_non_power_of_two_in_domain", scope=p)
            else:
                add("non_power_of_two", key, {key: value}, scope=p)
            add("below_min", key, {key: low - 1}, "illegal", scope=p)
            add("above_max", key, {key: high + 1}, "illegal", scope=p)
        else:
            add("non_power_of_two", key, {}, "unknown", "unbounded_domain", scope=p)
        dependencies = list(dict.fromkeys([*(p.get("dependencyRefs") or []), *expression_refs(p)]))
        if dependencies and not cyclic:
            for ref in dependencies:
                for kind, bound in (("dependency_min", views[ref]["low"]), ("dependency_max", views[ref]["high"])):
                    if _int(bound):
                        # The dependent value is derived and is not computed here.
                        add(kind, key + "." + ref, {ref: bound}, "unknown", "dependent_value_not_evaluated",
                            scope=p, derivedParameterRefs=[key])
                    else:
                        add(kind, key + "." + ref, {}, "unknown", "unbounded_domain", scope=p,
                            derivedParameterRefs=[key])
    for c in constraints:
        if "predicateRef" in c or not isinstance(c.get("forbidden"), list):
            add("forbidden_combination", c["id"], {}, "unknown", "predicate_not_evaluated", scope=c)
        forbidden = c.get("forbidden")
        if not isinstance(forbidden, list):
            continue
        for index, item in enumerate(forbidden):
            if not isinstance(item, dict) or not item:
                add("forbidden_combination", "%s.%d" % (c["id"], index), {}, "unknown",
                    "predicate_not_evaluated", scope=c)
            else:
                add("forbidden_combination", "%s.%d" % (c["id"], index), dict(item), "illegal", scope=c)
    by_definition = {}
    for inst in instances:
        if not isinstance(inst, dict) or not isinstance(inst.get("id"), str) or not isinstance(inst.get("definitionRef"), str):
            raise ValueError("Instance id and definitionRef are required")
        if inst.get("bindings") is not None and not isinstance(inst["bindings"], dict):
            raise ValueError("Instance bindings must be an object or absent")
        by_definition.setdefault(inst["definitionRef"], []).append(inst)
    for definition, group in by_definition.items():
        distinct = {json.dumps(i.get("bindings") or {}, sort_keys=True) for i in group}
        refs = dict(instanceRefs=[i["id"] for i in group])
        scope = dict(instanceScope=[i.get("instanceScope") for i in group],
                     sourceAnchor=[i.get("sourceAnchor") for i in group])
        if len(group) < 2:
            add("same_definition_instances", definition, {}, "unknown", "single_instance", scope=scope, **refs)
        elif any(not i.get("bindings") for i in group):
            add("same_definition_instances", definition, {}, "unknown", "instance_bindings_undefined", scope=scope,
                **refs, instanceBindings={i["id"]: dict(i.get("bindings") or {}) for i in group})
        elif len(distinct) < 2:
            add("same_definition_instances", definition, dict(group[0].get("bindings", {})),
                "unknown", "identical_bindings", scope=scope, **refs)
        else:
            add("same_definition_instances", definition, {}, "unknown", scope=scope, **refs,
                instanceBindings={i["id"]: dict(i.get("bindings", {})) for i in group})
    for item in candidates:
        touched = {item["subjectRef"].split(".")[0], *item["bindings"]}
        for bound in item.get("instanceBindings", {}).values():
            touched |= set(bound)
        refs = sorted(o["id"] for o in obligations
                      if touched & set(o.get("parameterRefs", []))
                      and (not o.get("candidateKinds") or item["kind"] in o["candidateKinds"]))
        item["obligationRefs"] = refs
        item["obligationStatus"] = "mapped" if refs else "unmapped"
    count = lambda s: sum(c["explorationStatus"] == s for c in candidates)
    return dict(candidates=candidates, diagnostics=diagnostics,
                summary=dict(total=len(candidates), unexplored=count("unexplored"),
                             explored=count("explored"), stale=count("stale"),
                             undetermined=count("undetermined"), notApplicable=count("not_applicable")))
