"""docs/44 section 9.2 analysis rules (dependency order, value provenance, legality, widths, coverage)
and section 9.4 profile difference."""
import ast
import re
from collections import deque

import expr_eval
import semiconductor_model as sm

LEGAL, ILLEGAL, UNKNOWN = "legal", "illegal", "unknown"
_TYPES = ("UInt", "Int", "Bool", "Enum")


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
    deps, invalid = {}, []
    for name, spec in parameters.items():
        refs = set(spec.get("dependencyRefs", []))
        if "derivedExpr" in spec:
            found = _names(spec["derivedExpr"])
            if found is not None:
                refs.update(found)
            else:
                invalid.append(name)
        deps[name] = sorted(refs)
    unknown_refs = {n: [r for r in d if r not in parameters] for n, d in deps.items()}
    unknown_refs = {n: r for n, r in unknown_refs.items() if r}
    state, order, cycle, stack, positions = {}, [], None, [], {}
    for name in sorted(parameters):
        if name in state:
            continue
        state[name], positions[name] = 1, len(stack)
        stack.append(name)
        frames = [iter(deps[name])]
        while frames and cycle is None:
            ref = next(frames[-1], None)
            if ref is None:
                done = stack.pop()
                positions.pop(done)
                state[done] = 2
                order.append(done)
                frames.pop()
            elif ref not in parameters or state.get(ref) == 2:
                continue
            elif state.get(ref) == 1:
                cycle = stack[positions[ref]:] + [ref]
            else:
                state[ref], positions[ref] = 1, len(stack)
                stack.append(ref)
                frames.append(iter(deps[ref]))
        if cycle:
            break
    # Independently order the resolvable subgraph even when another component
    # contains a cycle or an unresolved expression/reference.
    dependents = {name: [] for name in parameters}
    degree = {}
    for name, refs in deps.items():
        degree[name] = len(refs)
        for ref in refs:
            if ref in dependents:
                dependents[ref].append(name)
    ready = deque(sorted(n for n, d in degree.items() if d == 0 and n not in invalid))
    partial = []
    while ready:
        name = ready.popleft()
        partial.append(name)
        for child in sorted(dependents[name]):
            degree[child] -= 1
            if degree[child] == 0 and child not in invalid:
                ready.append(child)
    return {"status": "cycle" if cycle else "unknown" if invalid or unknown_refs else "ok",
            "order": [] if cycle else partial, "partialOrder": partial, "cycle": cycle or [],
            "unresolvedRefs": unknown_refs, "invalidExpressions": sorted(invalid),
            "blocked": sorted(set(parameters) - set(partial))}


def is_current(evidence, profile, snapshot):
    """Evidence is current only when it names the same profile and snapshot; a missing id is never current."""
    if not profile or not snapshot:
        return False
    return evidence.get("profile") == profile and evidence.get("snapshot") == snapshot


_DECIMAL = re.compile(r"(0|-?[1-9][0-9]*)\Z")


def _candidate(spec, ignore_default=False):
    """Map docs/44 9.1 candidate fields to the rule shape; (None, reason) when they cannot be decided."""
    out = dict(spec)
    domain = spec.get("legalDomain")
    if domain is not None:
        kind = domain.get("type") if isinstance(domain, dict) else None
        if kind == "integerRange" and spec.get("type") in ("UInt", "Int"):
            for key in ("minimum", "maximum"):
                bound = domain.get(key)
                if bound is None:
                    continue
                if not isinstance(bound, str) or not _DECIMAL.match(bound):
                    return None, "legal domain bound is not a decimal integer"
                out[key] = int(bound)
        elif kind == "enum" and spec.get("type") == "Enum" and isinstance(domain.get("values"), list):
            values = domain["values"]
            if not all(isinstance(v, dict) and v.get("type") == "string" and isinstance(v.get("value"), str)
                       for v in values):
                return None, "legal domain enum values are not strings"
            out["values"] = [v["value"] for v in values]
        else:
            return None, "legal domain is unknown or does not match the type"
    if "defaultValue" in spec and not ignore_default:
        default = spec["defaultValue"]
        if not isinstance(default, dict) or default.get("type") == "unknown" or "value" not in default:
            return None, "default value is unknown"
        out["default"] = default["value"]
    if spec.get("derivedExprRef") is not None and "derivedExpr" not in spec:
        return None, "derived expression reference is not resolved"
    return out, None


def _bind_expressions(parameters, expressions):
    out = {}
    for name, spec in parameters.items():
        ref = spec.get("derivedExprRef")
        if ref is not None and "derivedExpr" not in spec and ref in expressions:
            spec = dict(spec, derivedExpr=expressions[ref])
        out[name] = spec
    return out


def resolve(parameters, overrides=None, constraints=(), profile=None, snapshot=None, expressions=None):
    """Resolve values with provenance (default/profile_override/derived). Missing evidence stays unknown.

    profile/snapshot are echoed as given; None means not stated (unknown), never a default.
    expressions maps derivedExprRef ids to dependency expression text."""
    overrides = overrides or {}
    parameters = _bind_expressions(parameters, expressions or {})
    graph = dependency_order(parameters)
    result = {"order": graph, "parameters": {}, "constraints": [], "status": LEGAL,
              "profile": profile, "snapshot": snapshot}
    values, out = {}, result["parameters"]
    unresolved = graph["unresolvedRefs"]
    for name in graph["blocked"]:
        if name in graph["invalidExpressions"]:
            reason = "derived expression is not supported"
        elif name in unresolved:
            reason = "unresolved dependency: " + ", ".join(unresolved[name])
        else:
            reason = "blocked by dependency cycle or unresolved dependency"
        out[name] = _entry(UNKNOWN, reason=reason)
    for name in graph["partialOrder"]:
        spec = parameters[name]
        if spec.get("type") not in _TYPES:
            out[name] = _entry(UNKNOWN, reason="type is missing or not supported")
            continue
        # An explicit profile override does not depend on the default value.
        spec, reason = _candidate(spec, ignore_default=name in overrides)
        if spec is None:
            out[name] = _entry(UNKNOWN, reason=reason)
            continue
        if spec.get("type") == "Enum" and not isinstance(spec.get("values"), list):
            out[name] = _entry(UNKNOWN, reason="legal domain is missing for Enum")
            continue
        if name in unresolved:
            out[name] = _entry(UNKNOWN, reason="unresolved dependency: " + ", ".join(unresolved[name]))
            continue
        dependencies = set(spec.get("dependencyRefs", []))
        if "derivedExpr" in spec:
            dependencies.update(_names(spec["derivedExpr"]) or ())
        missing_dependencies = sorted(ref for ref in dependencies if ref not in values)
        if missing_dependencies:
            out[name] = _entry(UNKNOWN, reason="depends on unresolved parameter: " + ", ".join(missing_dependencies))
            continue
        if name in overrides and "derivedExpr" in spec:
            out[name] = _entry(UNKNOWN, "profile_override", reason="override of a derived parameter has no rule in docs/44 9.2")
            continue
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
                names = _names(spec["derivedExpr"])
                if names is None:
                    raise _Unknown("derived expression is not supported")
                missing = [r for r in names if r not in values]
                if missing:
                    raise _Unknown("depends on unresolved parameter: " + ", ".join(missing))
                try:
                    raw = sm.evaluate_expression(spec["derivedExpr"], values)
                except sm.ExpressionError as error:
                    raise _Unknown(error.rule + ": " + str(error)) from None
                if raw <= 0:
                    raise _Unknown("derived value is not positive; docs/44 9.2 gives no rule for it")
            values[name] = sm._parameter_value(spec, raw)
            out[name] = _entry(LEGAL, source, values[name])
        except _Unknown as error:
            out[name] = _entry(UNKNOWN, source, reason=str(error))
        except (ValueError, KeyError) as error:
            out[name] = _entry(ILLEGAL, source, raw, str(error))
    bad_override = [n for n in overrides if n not in parameters]
    for name in bad_override:
        out[name] = _entry(UNKNOWN, "profile_override",
                           reason="override of an undeclared parameter; docs/44 9.2 gives no rule for it")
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


def findings(resolved):
    """Every parameter and constraint that is not legal, with its reason; empty only when all are legal."""
    out = [dict(kind="parameter", name=name, legalStatus=entry["legalStatus"], reason=entry.get("reason"))
           for name, entry in resolved["parameters"].items() if entry["legalStatus"] != LEGAL]
    out += [dict(kind="constraint", index=c["index"], legalStatus=c["legalStatus"],
                 reason=c.get("reason"), detail=c.get("detail"))
            for c in resolved["constraints"] if c["legalStatus"] != LEGAL]
    return out


def _override(value):
    kind = value.get("type")
    if kind == "integer":
        return int(value["value"])
    if kind in ("bool", "string"):
        return value["value"]
    return None


def profile_report(profile_id, parameters, constraints, profiles):
    """Findings for one profile from its candidate records; a profile without parameter records is unknown, never legal."""
    own = [p for p in parameters if p.get("profileId") == profile_id]
    if not own:
        return dict(profileId=profile_id, status=UNKNOWN, findings=[dict(
            kind="profile", name=profile_id, legalStatus=UNKNOWN, reason="no parameter records for this profile")])
    specs = {p["id"]: dict(type=p["typeRef"], legalDomain=p["legalDomain"], defaultValue=p["defaultValue"],
                           dependencyRefs=p["dependencyRefs"], derivedExprRef=p["derivedExprRef"]) for p in own}
    overrides = {}
    for profile in profiles:
        if profile.get("profileId") != profile_id:
            continue
        for binding in profile["parameterBindings"]:
            value = _override(binding["value"])
            if value is not None:
                overrides[binding["parameterRef"]] = value
    constrained = [c for c in constraints if c.get("profileId") == profile_id]
    resolved = resolve(specs, overrides, [dict(reason=c["reason"]) for c in constrained], profile=profile_id)
    items = findings(resolved)
    parameter_anchors = {p["id"]: p.get("sourceAnchorRefs") or [] for p in own}
    for item in items:
        if item["kind"] == "constraint":
            item["ref"] = constrained[item["index"]]["id"]
            anchors = constrained[item["index"]].get("sourceAnchorRefs") or []
        elif item["kind"] == "parameter":
            anchors = parameter_anchors.get(item["name"], [])
        else:
            anchors = []
        if anchors:
            item["anchorRefs"] = anchors
    return dict(profileId=profile_id, status=resolved["status"], findings=items)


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
    def definition(instance):
        return instance.get("module"), instance.get("definitionRef")
    a, b = keyed(left), keyed(right)
    changed = sorted(k for k in a.keys() & b.keys() if definition(a[k]) != definition(b[k])
                     or a[k].get("parameters") != b[k].get("parameters"))
    return {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()), "changed": changed}


# Profile-to-profile configuration difference (docs/44 section 9.4).
# Pure functions over already elaborated results and snapshot records. Anything the inputs cannot show is "unknown";
# it is never reported as unchanged, not applicable, or passing.
_RANGE = re.compile(r"\[\s*(\d+)\s*:\s*(\d+)\s*\]")
_SCALAR = {"logic", "bit", "reg", "wire"}


def port_width(type_text):
    """Bit width of a port type string, or None when it is not a plain packed vector or scalar."""
    if not isinstance(type_text, str):
        return None
    ranges = _RANGE.findall(type_text)
    rest = _RANGE.sub("", type_text).strip()
    if rest not in _SCALAR:
        return None
    width = 1
    for high, low in ranges:
        width *= abs(int(high) - int(low)) + 1
    return width


def _usable(side):
    elab = side.get("elaboration")
    return isinstance(elab, dict) and elab.get("status") in ("elaborated", "partial") and not elab.get("truncated")


def _origin(side, name, parent):
    """Where a parameter value came from: only a top-level override is known from the profile alone."""
    overrides = (side.get("profile") or {}).get("parameterOverrides") or {}
    return "override" if parent is None and name in overrides else UNKNOWN


def _parameters(side):
    out = {}
    for item in side["elaboration"]["items"]:
        for name, value in sorted(item.get("parameters", {}).items()):
            out[(item["path"], name)] = dict(value=value, origin=_origin(side, name, item.get("parent")))
    return out


def _ports(side):
    out = {}
    for item in side["elaboration"]["items"]:
        for port in item.get("ports", []):
            out[(item["path"], port["name"])] = port
        if item.get("portCount", 0) > len(item.get("ports", [])):
            out[(item["path"], None)] = dict(truncated=True)
    return out


def _obligations(side):
    return {row["id"]: row for row in side.get("obligations", []) if row.get("profileId") == side.get("profileId")}


def _evidence(side):
    from collections import Counter
    rows = [row for row in side.get("runs", []) if row.get("profileId") == side.get("profileId")]
    counts = Counter(row["id"] for row in rows)
    return {row["id"]: dict(row, freshness=UNKNOWN) if counts[row["id"]] != 1 else
            dict(row, freshness="stale") if (row.get("snapshotId") is not None
                and row["snapshotId"] != side.get("snapshotId")) else row for row in rows}


def _executed_obligations(runs):
    return {ref for run in runs.values() if run.get("freshness") == "current"
            for ref in run.get("obligationRefs", [])}


def _state(obligation, executed):
    """Only a current run recorded for the same profile counts as executed."""
    if obligation is None:
        return UNKNOWN
    applicability = obligation.get("applicability")
    if applicability == "NA":
        return "notApplicable"
    if applicability != "applicable":
        return "undecided"
    return "runPresent" if obligation["id"] in executed else "notExecuted"


def run_obligation_refs(run, patterns):
    """Resolve executed result checkpoints to their explicitly linked obligations."""
    refs = set()
    for result in run.get("results", []):
        if result.get("status") not in ("pass", "fail", "inconclusive"):
            continue
        pattern = patterns.get(result.get("patternId"))
        if not pattern or run.get("profileId") not in pattern.get("profiles", []):
            continue
        for checkpoint in pattern.get("expected", []):
            if checkpoint.get("id") == result.get("checkpointId"):
                refs.update(checkpoint.get("obligationRefs", []))
    return sorted(refs)


def _complete(side):
    elab = side.get("elaboration") or {}
    return elab.get("status") == "elaborated" and not elab.get("truncated") and not elab.get("unresolved")


def _definition(item):
    return item.get("module"), item.get("definitionRef")


def _unambiguous_sides(base, target):
    """Exclude ambiguous identities on both sides before aligning elaborated objects."""
    from collections import Counter
    paths, ports, diagnostics = set(), set(), []
    for label, side in (("base", base), ("target", target)):
        items = side["elaboration"]["items"]
        for path, count in Counter(i["path"] for i in items).items():
            if count > 1:
                paths.add(path)
                diagnostics.append(dict(side=label, path=path, reason="duplicate_instance_path"))
        for item in items:
            for name, count in Counter(p["name"] for p in item.get("ports", [])).items():
                if count > 1:
                    ports.add((item["path"], name))
                    diagnostics.append(dict(side=label, path=item["path"], port=name, reason="duplicate_port"))
    if not diagnostics:
        return base, target, diagnostics
    def filtered(side):
        elab = side["elaboration"]
        items = [dict(item, ports=[p for p in item.get("ports", []) if (item["path"], p["name"]) not in ports])
                 for item in elab["items"] if item["path"] not in paths]
        return dict(side, elaboration=dict(elab, items=items, status="partial"))
    return filtered(base), filtered(target), diagnostics


def _requirement_states(side):
    """Read declared profile scope. Free-text conditions are displayed, never evaluated as expressions."""
    if not isinstance(side.get("requirements"), (list, tuple)):
        return None
    profile = side.get("profileId")
    rows = {}
    for requirement in side["requirements"] or []:
        rid = requirement.get("id")
        if not isinstance(rid, str):
            continue
        scope = requirement.get("applicability")
        profiles = scope.get("profiles") if isinstance(scope, dict) else None
        if not profile or not isinstance(profiles, list) or not profiles:
            state = UNKNOWN
        else:
            state = "applicable" if profile in profiles else "notApplicable"
        entry = dict(applicability=state, condition=scope.get("condition") if isinstance(scope, dict) else None,
                     revision=requirement.get("revision"), lifecycle=requirement.get("lifecycle"),
                     sourceAnchorRefs=requirement.get("sourceAnchorRefs", []))
        # Ambiguous IDs cannot safely be aligned across snapshots.
        rows[rid] = dict(applicability=UNKNOWN, condition=None, revision=None, lifecycle=None) if rid in rows else entry
    return rows


def _requirement_diff(base, target):
    a, b = _requirement_states(base), _requirement_states(target)
    if a is None or b is None:
        return [], "unknown"
    rows = []
    for rid in sorted(a.keys() | b.keys()):
        left, right = a.get(rid), b.get(rid)
        sa = left["applicability"] if left else "notPresent"
        sb = right["applicability"] if right else "notPresent"
        if left == right and sa != UNKNOWN:
            continue
        change = UNKNOWN if UNKNOWN in (sa, sb) else "added" if left is None else "removed" if right is None else "changed"
        rows.append(dict(id=rid, change=change, base=sa, target=sb, baseRecord=left, targetRecord=right))
    return rows, "compared"


def diff(base, target):
    """base/target: dict(snapshotId, profileId, profile, elaboration, obligations, runs)."""
    result = dict(base=dict(snapshotId=base.get("snapshotId"), profileId=base.get("profileId")),
                  target=dict(snapshotId=target.get("snapshotId"), profileId=target.get("profileId")))
    missing = [name for name, side in (("base", base), ("target", target)) if not _usable(side)]
    if missing:
        requirements, requirements_status = _requirement_diff(base, target)
        return dict(result, status=UNKNOWN, reason="elaboration unavailable: " + ", ".join(missing),
                    parameters=[], widths=[], instances=dict(added=[], removed=[], changed=[], unselected=[]),
                    obligations=[], evidence=[], requirements=requirements, requirementsStatus=requirements_status)
    base, target, identity_diagnostics = _unambiguous_sides(base, target)
    pa, pb = _parameters(base), _parameters(target)
    parameters = []
    for key in sorted(set(pa) | set(pb)):
        a, b = pa.get(key), pb.get(key)
        if a is None or b is None:
            absent_side = base if a is None else target
            change = ("added" if a is None else "removed") if _complete(absent_side) else UNKNOWN
        elif a["value"] != b["value"]:
            change = "changed"
        else:
            continue
        parameters.append(dict(path=key[0], name=key[1], change=change, base=a and a["value"], target=b and b["value"],
                               baseOrigin=a and a["origin"], targetOrigin=b and b["origin"]))
    ta, tb = _ports(base), _ports(target)
    widths = []
    for key in sorted(k for k in set(ta) | set(tb) if k[1] is not None):
        a, b = ta.get(key), tb.get(key)
        if (a is not None and b is not None and a["type"] == b["type"]
                and port_width(a["type"]) is not None):
            continue
        wa, wb = a and port_width(a["type"]), b and port_width(b["type"])
        if ((a is None and not _complete(base)) or (b is None and not _complete(target)) or
                (a is not None and wa is None) or (b is not None and wb is None)):
            change = UNKNOWN
        else:
            change = "added" if a is None else "removed" if b is None else "changed"
        widths.append(dict(path=key[0], port=key[1], change=change, baseType=a and a["type"], targetType=b and b["type"],
                           baseWidth=wa, targetWidth=wb))
    paths_a = {i["path"] for i in base["elaboration"]["items"]}
    paths_b = {i["path"] for i in target["elaboration"]["items"]}
    added, removed = paths_b - paths_a, paths_a - paths_b
    unresolved = (added if not _complete(base) else set()) | (removed if not _complete(target) else set())
    items_a = {i["path"]: i for i in base["elaboration"]["items"]}
    items_b = {i["path"]: i for i in target["elaboration"]["items"]}
    redefined = [dict(path=p, base=_definition(items_a[p]), target=_definition(items_b[p]))
                 for p in sorted(paths_a & paths_b) if _definition(items_a[p]) != _definition(items_b[p])]
    instances = dict(added=sorted(added) if _complete(base) else [],
                     removed=sorted(removed) if _complete(target) else [],
                     changed=redefined,
                     unselected=sorted(u["path"] for u in target["elaboration"].get("unselected", [])
                                       if u["path"] not in paths_b))
    oa, ob, ra, rb = _obligations(base), _obligations(target), _evidence(base), _evidence(target)
    executed_a, executed_b = _executed_obligations(ra), _executed_obligations(rb)
    obligations = []
    for oid in sorted(set(oa) | set(ob)):
        sa, sb = _state(oa.get(oid), executed_a), _state(ob.get(oid), executed_b)
        if sa != sb or sa in (UNKNOWN, "undecided"):
            obligations.append(dict(id=oid, base=sa, target=sb,
                                    baseAnchors=(oa.get(oid) or {}).get("sourceAnchorRefs", []),
                                    targetAnchors=(ob.get(oid) or {}).get("sourceAnchorRefs", [])))
    evidence = [dict(id=rid, side=label, profileId=row["profileId"], freshness=row.get("freshness", UNKNOWN),
                     result=row.get("result", UNKNOWN),
                     sourceAnchorRefs=row.get("sourceAnchorRefs", []),
                     counts=row.get("freshness") == "current" and bool(row.get("obligationRefs")))
                for label, runs in (("base", ra), ("target", rb)) for rid, row in sorted(runs.items())]
    requirements, requirements_status = _requirement_diff(base, target)
    partial = bool(not _complete(base) or not _complete(target)
                   or any(k[1] is None for k in list(ta) + list(tb))
                   or any(w["change"] == UNKNOWN for w in widths)
                   or any(r["change"] == UNKNOWN for r in requirements)
                   or (requirements_status == "unknown" and ("requirements" in base or "requirements" in target)))
    return dict(result, status="compared", partial=partial, identityDiagnostics=identity_diagnostics, parameters=parameters, widths=widths,
                instances=instances, unresolvedInstances=sorted(unresolved), obligations=obligations, evidence=evidence,
                requirements=requirements, requirementsStatus=requirements_status)


def profile_identity(profile_id, resolved, config_digest=None):
    """Identity from resolved per-parameter values and the elaboration configDigest (tops, sources, parser version);
    a display name or one shared value never makes profiles equal."""
    import hashlib
    import json
    items = {n: [e.get("legalStatus"), e.get("value")] for n, e in sorted(resolved["parameters"].items())}
    blob = json.dumps(dict(parameters=items, configDigest=config_digest), sort_keys=True, default=str)
    return "sha256:" + hashlib.sha256(blob.encode()).hexdigest()


def _applicability(requirement, resolved):
    text = requirement.get("applicableWhen")
    if text is None:
        return {"applicability": "applicable", "basis": "unconditional"}
    outcome = _constraint({"predicateText": text}, resolved["values"], resolved["parameters"])
    state = {LEGAL: "applicable", ILLEGAL: "not_applicable"}.get(outcome["legalStatus"], "unknown")
    return {"applicability": state, "basis": "predicate"}


def _profile_view(profile, parameters, constraints, widths, requirements, evidence, config_digest):
    snapshot = profile.get("snapshotId")
    resolved = resolve(parameters, profile.get("overrides"), constraints, profile=profile["id"], snapshot=snapshot)
    digest = profile_identity(profile["id"], resolved, config_digest)
    dependency_known = config_digest is not None
    return {
        "id": profile["id"], "identity": digest, "dependencyKnown": dependency_known,
        "legalStatus": resolved["status"],
        "parameters": resolved["parameters"],
        "widths": {n: width(e, resolved) for n, e in widths.items()},
        "requirements": {r["id"]: _applicability(r, resolved) for r in requirements},
        "evidence": [dict(e, currentForProfile=True) for e in evidence
                     if dependency_known and snapshot and e.get("snapshotId") == snapshot
                     and e.get("profileRef") == profile["id"] and e.get("profileIdentity") == digest],
    }


def profile_diff(parameters, left, right, constraints=(), widths=None, requirements=(), evidence=()):
    """Diff two profiles of one module: parameter values, widths, requirement applicability, current evidence.

    Evidence counts for a profile only if it names that profile and its identity digest; evidence of the other
    profile is never carried over (docs/92 section 6: other profiles default to unverified, reuse needs review).
    """
    widths = widths or {}
    a, b = [_profile_view(p, parameters, constraints, widths, requirements, evidence,
                          (p.get("elaboration") or {}).get("configDigest")) for p in (left, right)]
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
    def passed(view):
        return {e["requirementRef"] for e in view["evidence"]
                if e.get("result") == "pass" and isinstance(e.get("requirementRef"), str)}
    unverified = sorted(passed(a) - passed(b))
    instance_comparison = {"status": "unknown", "changes": [], "unresolvedRefs": []}
    sides = (left, right)
    if all(isinstance(p.get("elaboration"), dict) and p.get("snapshotId")
           and p["elaboration"].get("snapshotId") == p["snapshotId"]
           and p["elaboration"].get("profileId") == p["id"] for p in sides):
        from variant_diff import diff_profiles
        compared = diff_profiles(
            dict(profile=left["id"], result=left["elaboration"]),
            dict(profile=right["id"], result=right["elaboration"]))
        instance_comparison = dict(status="partial" if compared["unresolvedRefs"] else "compared",
                                   changes=compared["changes"], unresolvedRefs=compared["unresolvedRefs"])
    return {
        "left": a, "right": b, "changes": changes,
        "instanceComparison": instance_comparison,
        "sameIdentity": a["identity"] == b["identity"] and a["dependencyKnown"] and b["dependencyKnown"],
        "rightUnverifiedRequirements": [r for r in unverified
                                        if b["requirements"].get(r, {}).get("applicability") != "not_applicable"],
        "reuse": "not_reviewed" if a["evidence"] else "none",
        "unresolvedRefs": sorted({n for v in (a, b) for n, e in v["parameters"].items() if e["legalStatus"] == UNKNOWN}),
    }
