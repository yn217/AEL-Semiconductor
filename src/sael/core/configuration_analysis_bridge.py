"""Resolve a scoped §9.1 candidate catalog with the existing §9.2 rules."""
from . import configuration_contract as rules
from .configuration_record_catalog import configuration_catalog


def resolve_configuration_records(records, profile_ref, *, snapshot, profile, types, expressions, anchor_ids=None,
                                  reference_records=()):
    """Resolve explicit candidate references without treating labels as expressions.

    Types and expressions are scoped reference descriptors. Their source anchors
    must resolve in the supplied anchor catalog. Unscoped values stay unknown.
    """
    catalog = configuration_catalog(records, snapshot, profile, anchor_ids=anchor_ids, reference_records=reference_records)
    def unknown(reason):
        return dict(status="unknown", reason=reason, findings=catalog["findings"], approved=False)
    if catalog["status"] != "candidate" or catalog["findings"]:
        return unknown("candidate catalog is incomplete or has findings")
    if any(state != "resolved" for state in catalog["provenance"].values()):
        return unknown("source anchors are unresolved")
    by_id = catalog["records"]
    selected = by_id.get(profile_ref)
    if not selected or selected["kind"] != "ConfigurationProfile":
        return unknown("configuration profile is unresolved")
    instance = selected["instancePath"]
    params = [r for r in by_id.values() if r["kind"] == "Parameter" and r["instancePath"] == instance]
    if not params or len({p["name"] for p in params}) != len(params):
        return unknown("parameter names are missing or ambiguous")
    names = {p["id"]: p["name"] for p in params}
    resolved_refs = {}
    def reference(ref, registry, kind, field):
        item = registry.get(ref) if ref else None
        valid = (isinstance(item, dict) and item.get("kind") == kind
                 and (item.get("snapshotId"), item.get("profileId"), item.get("instancePath"))
                 == (snapshot, profile, instance)
                 and isinstance(item.get("sourceAnchorRefs"), list) and bool(item["sourceAnchorRefs"])
                 and all(isinstance(a, str) and a in anchor_ids for a in item["sourceAnchorRefs"])
                 and isinstance(item.get(field), str) and bool(item[field].strip()))
        if ref:
            resolved_refs[ref] = "resolved" if valid else "unknown"
        return item[field] if valid else None

    def expression(ref, kind):
        return reference(ref, expressions, kind, "text")
    specs = {}
    for p in params:
        spec = dict(type=reference(p["typeRef"], types, "Type", "type") or "unknown", legalDomain=p["legalDomain"],
                    defaultValue=p["defaultValue"], dependencyRefs=[names.get(r, r) for r in p["dependencyRefs"]])
        ref = p["derivedExprRef"]
        if ref:
            spec["derivedExprRef"] = ref
            text = expression(ref, "Expression")
            if text is not None:
                spec["derivedExpr"] = text
        specs[p["name"]] = spec
    overrides, blocked = {}, {}
    bound = {b["parameterRef"] for b in selected["parameterBindings"]}
    expected_types = {"UInt": "integer", "Int": "integer", "Bool": "bool", "Enum": "string"}
    for p in params:
        spec = specs[p["name"]]
        kind = p["defaultValue"]["type"]
        expected = expected_types.get(spec["type"])
        if p["id"] not in bound and not p["derivedExprRef"] and kind != "unknown" and expected and kind != expected:
            blocked[p["name"]] = ("illegal", "default")
            spec["type"] = "unknown"
    for binding in selected["parameterBindings"]:
        ref, value = binding["parameterRef"], binding["value"]
        if ref not in names:
            return unknown("binding belongs to another instance")
        name, kind = names[ref], value["type"]
        expected = expected_types.get(specs[name]["type"])
        if kind == "unknown" or expected is None or kind != expected:
            # Prevent fallback to a default or a derived value for an unknown binding.
            blocked[name] = ("unknown" if kind == "unknown" or expected is None else "illegal", "profile_override")
            specs[name]["type"] = "unknown"
        else:
            overrides[name] = int(value["value"]) if kind == "integer" else value["value"]
    constraints = [dict(reason=r["reason"], predicateText=expression(r["predicateRef"], "Predicate"), id=r["id"])
                   for r in by_id.values() if r["kind"] == "VariantConstraint" and r["instancePath"] == instance]
    result = rules.resolve(specs, overrides, constraints, profile=profile, snapshot=snapshot)
    for name, (status, source) in blocked.items():
        result["parameters"][name] = dict(legalStatus=status, source=source, reason="value type is unknown or incompatible")
    statuses = [r["legalStatus"] for r in result["parameters"].values()] + [r["legalStatus"] for r in result["constraints"]]
    result["status"] = rules.ILLEGAL if rules.ILLEGAL in statuses else rules.UNKNOWN if rules.UNKNOWN in statuses else rules.LEGAL
    links = catalog["referenceLinks"].get(profile_ref, [])
    if any(link["field"] == "compileProfileRef" and link["status"] != "resolved" for link in links):
        if result["status"] == rules.LEGAL:
            result["status"] = rules.UNKNOWN
    for constraint, outcome in zip(constraints, result["constraints"]):
        outcome["constraintRef"] = constraint["id"]
    return dict(result, approved=False, provenance=catalog["provenance"], referenceStatus=resolved_refs,
                referenceLinks=catalog["referenceLinks"])
