"""Chiplet/Die link combination exploration (docs/53 §9.3). Pure functions, nothing is executed or approved.

Six fixed axes are expanded per Link. Each (link, axis) gets exactly one state:
  unknown      a required fact is missing or undeclared; never treated as applicable or excluded
  out_of_scope explicitly excluded with a reason and source anchors (never inferred)
  unexplored   applicable, but no case is registered yet
  registered   candidate cases are registered for the 33-35 exploration plan
Registered axes also report their 09 obligation mapping (mapped / unmapped); a registration is not a
verification result, and nothing here derives rules or priorities from the RTL.
"""
AXES = {
    "training_x_request": ("training", "requests"),
    "active_x_lane_fault": ("active", "lanes"),
    "retry_x_credit_return": ("retry", "credit"),
    "one_side_reset_x_in_flight": ("reset", "inFlight"),
    "power_down_x_wake": ("powerDown", "wake"),
    "degraded_width": ("lanes", "width"),
}
STATES = ("unknown", "out_of_scope", "unexplored", "registered")


def _list(value, name):
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ValueError(name + " must be a list of non-empty strings")
    return value


def explore(contract, obligations, registrations=None, exclusions=None):
    """contract: {profileId, snapshotId, links: [{id, defined: [facts], undefined: [facts]}]}.

    A fact is applicable only when listed in `defined`; listed in `undefined` or in neither means unknown.
    obligations: ids of the current 09 obligations. registrations: {"link/axis": {caseRefs, obligationRefs,
    profileId, snapshotId}}. exclusions: {"link/axis": {reason, sourceAnchorRefs}}."""
    if not isinstance(contract, dict) or not isinstance(contract.get("links"), list):
        raise ValueError("contract requires a links list")
    for key in ("profileId", "snapshotId"):
        if not isinstance(contract.get(key), str) or not contract[key]:
            raise ValueError("contract requires " + key)
    known = set(_list(list(obligations), "obligations"))
    registrations, exclusions = registrations or {}, exclusions or {}
    if not isinstance(registrations, dict) or not isinstance(exclusions, dict):
        raise ValueError("registrations and exclusions must be objects")
    seen, rows = set(), []
    for link in contract["links"]:
        link_id = link.get("id") if isinstance(link, dict) else None
        if not isinstance(link_id, str) or not link_id or link_id in seen:
            raise ValueError("each link needs a unique string id")
        seen.add(link_id)
        defined = set(_list(link.get("defined", []), "defined"))
        undefined = set(_list(link.get("undefined", []), "undefined"))
        if defined & undefined:
            raise ValueError("fact both defined and undefined: " + ", ".join(sorted(defined & undefined)))
        for axis, facts in AXES.items():
            key = link_id + "/" + axis
            row = dict(linkId=link_id, axis=axis, key=key, state=None, reasons=[], caseRefs=[],
                       obligationRefs=[], obligationMapping=None)
            missing = [f for f in facts if f not in defined]
            exclusion = exclusions.get(key)
            if exclusion is not None and key in registrations:
                row.update(state="unknown", reasons=["registration_exclusion_conflict"])
            elif exclusion is not None:
                if not (isinstance(exclusion, dict) and exclusion.get("reason")
                        and _list(exclusion.get("sourceAnchorRefs", []), "sourceAnchorRefs")):
                    row.update(state="unknown", reasons=["exclusion_without_reason_or_anchor"])
                else:
                    row.update(state="out_of_scope", reasons=[exclusion["reason"]])
            elif missing:
                row.update(state="unknown", reasons=["undefined_fact:" + f if f in undefined else "undeclared_fact:" + f
                                                     for f in missing])
            else:
                reg = registrations.get(key)
                if reg is None:
                    row.update(state="unexplored")
                elif (reg.get("profileId"), reg.get("snapshotId")) != (contract["profileId"], contract["snapshotId"]):
                    row.update(state="unexplored", reasons=["stale_registration"])
                else:
                    cases = _list(reg.get("caseRefs", []), "caseRefs")
                    refs = _list(reg.get("obligationRefs", []), "obligationRefs")
                    if not cases:
                        row.update(state="unexplored", reasons=["no_cases"])
                    else:
                        bad = [r for r in refs if r not in known]
                        mapping = "mapped" if refs and not bad else "unmapped"
                        row.update(state="registered", caseRefs=cases, obligationRefs=refs, obligationMapping=mapping,
                                   reasons=["unknown_obligation:" + r for r in bad])
            rows.append(row)
    valid_keys = {r["key"] for r in rows}
    if (set(registrations) | set(exclusions)) - valid_keys:
        raise ValueError("registration or exclusion refers to an unknown link/axis")
    counts = {s: sum(r["state"] == s for r in rows) for s in STATES}
    return dict(profileId=contract["profileId"], snapshotId=contract["snapshotId"], rows=rows, counts=counts,
                unmappedRegistered=sorted(r["key"] for r in rows if r["obligationMapping"] == "unmapped"),
                complete=False, approval="not_reviewed")
