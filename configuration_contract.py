"""docs/44 section 9.2 analysis rules: dependency order, value provenance, legality, widths, coverage."""
import ast

import expr_eval
import semiconductor_model as sm

LEGAL, ILLEGAL, UNKNOWN = "legal", "illegal", "unknown"


def _names(expression):
    if type(expression) is int:
        return []
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError, TypeError):
        return None
    functions = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in functions})


def dependency_order(parameters):
    """Topological order of parameters by derivedExpr/dependencyRefs; cycles are diagnosed, never ordered."""
    deps = {}
    for name, spec in parameters.items():
        refs = set(spec.get("dependencyRefs", []))
        if "derivedExpr" in spec:
            found = _names(spec["derivedExpr"])
            if found is not None:
                refs.update(found)
        deps[name] = sorted(refs)
    unknown_refs = {n: [r for r in d if r not in parameters] for n, d in deps.items()}
    unknown_refs = {n: r for n, r in unknown_refs.items() if r}
    state, order, cycle = {}, [], None

    def visit(name, stack):
        nonlocal cycle
        if cycle or name not in parameters:
            return
        if state.get(name) == 1:
            cycle = stack[stack.index(name):] + [name]
            return
        if state.get(name) == 2:
            return
        state[name] = 1
        for ref in deps[name]:
            visit(ref, stack + [name])
        state[name] = 2
        order.append(name)

    for name in sorted(parameters):
        visit(name, [])
    if cycle:
        return {"status": "cycle", "order": [], "cycle": cycle, "unresolvedRefs": unknown_refs}
    return {"status": "ok", "order": order, "cycle": [], "unresolvedRefs": unknown_refs}


def resolve(parameters, overrides=None, constraints=()):
    """Resolve values with provenance (default/profile_override/derived). Missing evidence stays unknown."""
    overrides = overrides or {}
    graph = dependency_order(parameters)
    result = {"order": graph, "parameters": {}, "constraints": [], "status": LEGAL}
    if graph["status"] == "cycle":
        result["status"] = UNKNOWN
        for name in parameters:
            result["parameters"][name] = _entry(UNKNOWN, reason="dependency cycle: " + " -> ".join(graph["cycle"]))
        return result
    values, out = {}, result["parameters"]
    for name in graph["order"]:
        spec = parameters[name]
        if name in overrides:
            source, raw = "profile_override", overrides[name]
        elif "derivedExpr" in spec:
            source, raw = "derived", None
        elif "default" in spec:
            source, raw = "default", spec["default"]
        else:
            out[name] = _entry(UNKNOWN, reason="no default and no override")
            continue
        try:
            if source == "derived":
                missing = [r for r in _names(spec["derivedExpr"]) or [] if r not in values]
                if _names(spec["derivedExpr"]) is None:
                    raise _Unknown("derived expression is not supported")
                if missing:
                    raise _Unknown("depends on unresolved parameter: " + ", ".join(missing))
                try:
                    raw = sm.evaluate_width(spec["derivedExpr"], values)
                except sm.ExpressionError as error:
                    raise _Unknown(error.rule + ": " + str(error)) from None
            values[name] = sm._parameter_value(spec, raw)
            out[name] = _entry(LEGAL, source, values[name])
        except _Unknown as error:
            out[name] = _entry(UNKNOWN, source, reason=str(error))
        except (ValueError, KeyError) as error:
            out[name] = _entry(ILLEGAL, source, raw, str(error))
    bad_override = [n for n in overrides if n not in parameters]
    for name in bad_override:
        out[name] = _entry(ILLEGAL, "profile_override", overrides[name], "override of an undeclared parameter")
    for index, constraint in enumerate(constraints):
        outcome = _constraint(constraint, values, out)
        outcome["index"] = index
        result["constraints"].append(outcome)
    statuses = [e["legalStatus"] for e in out.values()] + [c["legalStatus"] for c in result["constraints"]]
    result["status"] = ILLEGAL if ILLEGAL in statuses else UNKNOWN if UNKNOWN in statuses else LEGAL
    result["values"] = values
    return result


class _Unknown(Exception):
    pass


def _entry(status, source=None, value=None, reason=None):
    entry = {"legalStatus": status, "source": source}
    if status != UNKNOWN or value is not None:
        entry["value"] = value
    if reason:
        entry["reason"] = reason
    return entry


def _constraint(constraint, values, entries):
    text = constraint.get("predicateText")
    base = {"reason": constraint.get("reason")}
    if not isinstance(text, str):
        return dict(base, legalStatus=UNKNOWN, detail="no predicate text")
    try:
        bindings = {k: expr_eval.binding_from_text(str(v).lower() if type(v) is bool else str(v))
                    for k, v in values.items() if type(v) in (int, bool)}
        outcome = expr_eval.evaluate_condition(text, bindings)
    except (ValueError, TypeError) as error:
        return dict(base, legalStatus=UNKNOWN, detail=str(error))
    value = outcome.get("value")
    if outcome["status"] != "value" or not value or value.get("type") != "Bool":
        return dict(base, legalStatus=UNKNOWN, detail="predicate could not be decided")
    return dict(base, legalStatus=LEGAL if value["value"] else ILLEGAL)


def width(expression, resolved):
    """Evaluate a width expression against resolved values; unresolved inputs give unknown, not a number."""
    values = resolved.get("values", {})
    try:
        return {"status": "value", "value": sm.evaluate_width(expression, values), "expr": expression}
    except sm.ExpressionError as error:
        status = "unknown" if error.rule == "LNG-004" else "error"
        return {"status": status, "rule": error.rule, "message": str(error), "expr": expression}


def coverage(space_size, selected_profiles):
    """Whole configuration space is kept apart from the selected profiles; no rate for unknown/infinite space."""
    selected = len(set(selected_profiles))
    out = {"selectedProfiles": selected, "spaceSize": space_size, "rate": None}
    if type(space_size) is not int or space_size <= 0:
        out["rateStatus"] = "unknown" if space_size in (None, "unknown") else "no_rate"
    elif selected > space_size:
        out["rateStatus"] = "inconsistent"
    else:
        out["rate"], out["rateStatus"] = selected / space_size, "value"
    return out


def active_instance_diff(left, right):
    """Compare profiles by active instances only (docs/92); inactive generate branches never count."""
    def keyed(instances):
        return {tuple((s["kind"], s["name"], s.get("index")) for s in i["pathSegments"]): i
                for i in instances if i.get("active") is True}
    a, b = keyed(left), keyed(right)
    changed = sorted(k for k in a.keys() & b.keys() if a[k].get("definition") != b[k].get("definition")
                     or a[k].get("parameters") != b[k].get("parameters"))
    return {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()), "changed": changed}


def profile_identity(profile_id, resolved):
    """Identity from resolved per-parameter values; a display name or one shared value never makes profiles equal."""
    import hashlib
    import json
    items = {n: [e.get("legalStatus"), e.get("value")] for n, e in sorted(resolved["parameters"].items())}
    blob = json.dumps(items, sort_keys=True, default=str)
    return "sha256:" + hashlib.sha256(blob.encode()).hexdigest()


def _applicability(requirement, resolved):
    text = requirement.get("applicableWhen")
    if text is None:
        return {"applicability": "applicable", "basis": "unconditional"}
    outcome = _constraint({"predicateText": text}, resolved["values"], resolved["parameters"])
    state = {LEGAL: "applicable", ILLEGAL: "not_applicable"}.get(outcome["legalStatus"], "unknown")
    return {"applicability": state, "basis": "predicate"}


def _profile_view(profile, parameters, constraints, widths, requirements, evidence):
    resolved = resolve(parameters, profile.get("overrides"), constraints)
    digest = profile_identity(profile["id"], resolved)
    return {
        "id": profile["id"], "identity": digest, "legalStatus": resolved["status"],
        "parameters": resolved["parameters"],
        "widths": {n: width(e, resolved) for n, e in widths.items()},
        "requirements": {r["id"]: _applicability(r, resolved) for r in requirements},
        "evidence": [dict(e, currentForProfile=True) for e in evidence
                     if e.get("profileRef") == profile["id"] and e.get("profileIdentity") == digest],
    }


def profile_diff(parameters, left, right, constraints=(), widths=None, requirements=(), evidence=()):
    """Diff two profiles of one module: parameter values, widths, requirement applicability, current evidence.

    Evidence counts for a profile only if it names that profile and its identity digest; evidence of the other
    profile is never carried over (docs/92 section 6: other profiles default to unverified, reuse needs review).
    """
    widths = widths or {}
    a, b = [_profile_view(p, parameters, constraints, widths, requirements, evidence) for p in (left, right)]
    changes = {"parameters": [], "widths": [], "requirements": []}
    for name in sorted(a["parameters"].keys() | b["parameters"].keys()):
        x, y = a["parameters"].get(name), b["parameters"].get(name)
        if x != y:
            changes["parameters"].append({"name": name, "left": x, "right": y})
    for name in sorted(widths):
        if a["widths"][name] != b["widths"][name]:
            changes["widths"].append({"name": name, "left": a["widths"][name], "right": b["widths"][name]})
    for rid in sorted(a["requirements"]):
        if a["requirements"][rid] != b["requirements"][rid]:
            changes["requirements"].append({"id": rid, "left": a["requirements"][rid], "right": b["requirements"][rid]})
    unverified = sorted({e["requirementRef"] for e in a["evidence"]} - {e["requirementRef"] for e in b["evidence"]})
    return {
        "left": a, "right": b, "changes": changes,
        "sameIdentity": a["identity"] == b["identity"],
        "rightUnverifiedRequirements": [r for r in unverified
                                        if b["requirements"].get(r, {}).get("applicability") != "not_applicable"],
        "reuse": "not_reviewed" if a["evidence"] else "none",
        "unresolvedRefs": sorted({n for v in (a, b) for n, e in v["parameters"].items() if e["legalStatus"] == UNKNOWN}),
    }
