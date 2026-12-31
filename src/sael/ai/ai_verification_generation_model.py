"""docs/81 7.1 target splitting (candidate contract). Never approves, edits obligations, or infers expectations."""
from verification_plan import VIEWPOINT_ORDER

VIEWPOINT_VERSION = 1
STATES = ("generatable", "not_applicable_candidate", "spec_undecided", "insufficient_material")


def target_key(obligation_id, profile_id, case_id=None, expectation_id=None, viewpoint_version=VIEWPOINT_VERSION):
    for value in (obligation_id, profile_id):
        if not isinstance(value, str) or not value:
            raise ValueError("obligationId and profileId are required")
    for value in (case_id, expectation_id):
        if value is not None and (not isinstance(value, str) or not value):
            raise ValueError("Invalid case/expectation id")
    if expectation_id is not None and case_id is None:
        raise ValueError("expectationId requires caseId")
    if type(viewpoint_version) is not int or viewpoint_version < 1:
        raise ValueError("Invalid viewpointVersion")
    return (obligation_id, profile_id, case_id, expectation_id, viewpoint_version)


EXPECTATION_KINDS = ("literal", "expression", "hold", "dont_care")


def classify(obligation, expectation=None):
    """Return (state, reason). Missing evidence is never promoted to generatable."""
    if obligation.get("viewpoint") not in VIEWPOINT_ORDER:
        return "spec_undecided", "unknown viewpoint"
    applicability = obligation.get("applicability")
    if applicability == "NA":
        if obligation.get("reviewId"):
            return "not_applicable_candidate", obligation.get("reason") or "NA"
        return "spec_undecided", "NA without review"
    if applicability != "applicable":
        return "spec_undecided", "applicability undecided"
    if not obligation.get("sourceAnchorRefs"):
        return "insufficient_material", "no source anchor"
    if expectation is not None:
        state, reason = _expectation_state(expectation)
        if state:
            return state, reason
    return "generatable", ""


def _expectation_state(expectation):
    value = expectation.get("expectation")
    if not isinstance(value, dict) or value.get("kind") not in EXPECTATION_KINDS:
        return "spec_undecided", "expectation undecided"
    if value["kind"] in ("literal", "expression"):
        literal = value.get("value")
        if (literal is None or isinstance(literal, str) and
                literal.strip().casefold() in ("", "tbd", "todo", "unknown", "未定", "未確定")):
            return "spec_undecided", "expectation value undecided"
    if not value.get("sourceAnchorRefs"):
        return "insufficient_material", "expectation has no source anchor"
    return None, ""


def split_targets(obligations, cases, profile_id, excluded=()):
    """Join obligations with InteractionCase expectations. Unregistered links become obligation proposals."""
    by_id = {}
    for ob in obligations:
        if ob["id"] in by_id:
            raise ValueError("Duplicate obligation id: " + ob["id"])
        by_id[ob["id"]] = ob
    targets, proposals, unresolved, seen = [], [], [], set()

    def add(ob, case_id=None, exp_id=None, expectation=None):
        version = ob.get("viewpointVersion")
        if type(version) is not int or version < 1:
            unresolved.append(dict(obligationId=ob["id"], code="viewpoint_version_missing"))
            return
        key = target_key(ob["id"], profile_id, case_id, exp_id, version)
        if key in seen:
            return
        seen.add(key)
        state, reason = classify(ob, expectation)
        targets.append(dict(key=key, viewpoint=ob.get("viewpoint"), state=state, reason=reason))

    for ob in obligations:
        if ob.get("profileId") == profile_id:
            add(ob)
    for case in cases:
        if case.get("lifecycle") == "deprecated" or case.get("profileId") not in (None, profile_id):
            continue
        # InteractionCase stores obligationRefs on each expectation. Keep the
        # older case-level obligationRef usable for callers of this library.
        legacy = case.get("obligationRef")
        expectations = case.get("expectations") or []
        if not expectations:
            if legacy in by_id:
                if by_id[legacy].get("profileId") == profile_id:
                    add(by_id[legacy], case["id"])
            elif legacy not in excluded:
                proposal = dict(caseId=case["id"], task="obligation_proposal")
                if legacy is not None:
                    proposal["obligationRef"] = legacy
                proposals.append(proposal)
            continue
        for exp in expectations:
            if "obligationRefs" in exp:
                refs, checked = exp["obligationRefs"] or [], exp
            else:
                refs = [] if legacy is None else [legacy]
                checked = dict(exp, expectation=exp.get("expectation", exp.get("expected")))
            if not refs:
                proposals.append(dict(caseId=case["id"], expectationId=exp["id"], task="obligation_proposal"))
            for ref in dict.fromkeys(refs):
                if ref in excluded:
                    continue
                ob = by_id.get(ref)
                if ob is None:
                    proposals.append(dict(caseId=case["id"], expectationId=exp["id"], obligationRef=ref, task="obligation_proposal"))
                elif ob.get("profileId") == profile_id:
                    add(ob, case["id"], exp["id"], checked)

    groups = {}
    for ob in obligations:
        if ob.get("profileId") == profile_id and ob.get("condition"):
            groups.setdefault((ob["requirementId"], ob["acceptanceId"], ob["viewpoint"], ob["condition"]), []).append(ob["id"])
    merges = [sorted(ids) for ids in groups.values() if len(ids) > 1]
    return dict(targets=targets, proposals=proposals, mergeCandidates=sorted(merges), unresolved=unresolved)


def split_leaf_targets(requirements, obligations, cases, profile_id):
    """Check Requirement(leaf)->Acceptance->Obligation, then join cases. Broken chains are reported, never targeted."""
    reqs = {}
    for req in requirements:
        if req.get("id") in reqs:
            raise ValueError("Duplicate requirement id: " + str(req.get("id")))
        reqs[req.get("id")] = req
    chained, unresolved = [], []
    for ob in obligations:
        req = reqs.get(ob.get("requirementId"))
        if req is None:
            code = "requirement_missing"
        elif req.get("verificationScope") != "leaf":
            code = "requirement_not_leaf"
        elif ob.get("acceptanceId") not in [a.get("id") for a in req.get("acceptance") or [] if isinstance(a, dict)]:
            code = "acceptance_missing"
        else:
            chained.append(ob)
            continue
        unresolved.append(dict(obligationId=ob.get("id"), code=code))
    broken = {u["obligationId"] for u in unresolved}
    result = split_targets(chained, cases, profile_id, excluded=broken)
    for target in result["targets"]:
        target["conditionScope"] = condition_viewpoints({target["viewpoint"]} & set(VIEWPOINT_ORDER))
    result["unresolved"] = unresolved + result["unresolved"]
    return result


def condition_viewpoints(applicable_viewpoints):
    """Expand to the 17-ID scope. Viewpoints not stated applicable stay unassessed, not skipped."""
    unknown = set(applicable_viewpoints) - set(VIEWPOINT_ORDER)
    if unknown:
        raise ValueError("Unknown viewpoint: " + ", ".join(sorted(unknown)))
    return {v: ("applicable" if v in applicable_viewpoints else "not_assessed") for v in VIEWPOINT_ORDER}


def generation_request_for(target, *, requirement_refs, approved_anchors,
                           context_manifest_ref, existing_pattern_refs=(), method_candidates=()):
    """Bind a generatable target to an explicit request. Missing inputs never become expectations."""
    from ai_verification_generation import validate_request
    if target.get("state") != "generatable":
        return {"status": "needs_input", "problems": [target.get("reason") or "target not generatable"]}
    obligation, profile, case, expectation, version = target["key"]
    key = {"obligationId": obligation, "profileId": profile, "viewpointVersion": str(version)}
    if case is not None:
        key["caseId"] = case
    if expectation is not None:
        key["expectationId"] = expectation
    request = {"targetKey": key, "requirementRefs": list(requirement_refs), "obligationRefs": [obligation],
               "expectationRefs": [expectation] if expectation is not None else [],
               "approvedSpecAnchors": list(approved_anchors), "contextManifestRef": context_manifest_ref,
               "existingPatternRefs": list(existing_pattern_refs), "methodCandidates": list(method_candidates)}
    if case is not None:
        request["caseRef"] = case
    problems = validate_request(request)
    if not approved_anchors:
        problems.append("approved specification anchors are required")
    return {"status": "needs_input" if problems else "ready", "problems": problems,
            "request": None if problems else request}
