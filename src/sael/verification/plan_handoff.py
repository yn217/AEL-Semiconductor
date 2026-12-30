"""Read-only, current-snapshot handoff for an approved verification plan."""
from model_loader import profiles
from sael.verification.plan_coverage import expectation_defined, preconditions_defined
from sael.verification.verification_pattern_detail import is_tbd


def handoff(model, pattern_id):
    pattern = model.records.get(pattern_id, {})
    if pattern.get("kind") != "VerificationPattern" or model.profile not in pattern.get("profiles", ()):
        raise ValueError("Active verification pattern required")
    issues = []

    def known(value):
        return expectation_defined(value) and not is_tbd(value)

    def approved(key):
        return model.reviews.get(key, {}).get("decision") == "approved"

    if pattern.get("lifecycle") != "approved":
        issues.append("パタンの承認済み lifecycle を確認できません")
    if not approved(pattern_id):
        issues.append("パタンの現行版が未承認")
    if not preconditions_defined(pattern):
        issues.append("前提条件が未確定")
    obligations = {key: model.records[key] for cp in pattern.get("expected", ())
                   for key in cp.get("obligationRefs", ())
                   if model.records.get(key, {}).get("kind") == "VerificationObligation"}
    stimulus = pattern.get("stimulus", ())
    steps = {s["id"]: s for s in stimulus}
    if len(steps) != len(stimulus):
        issues.append("刺激 ID が重複しています")
    checkpoints = pattern.get("expected", ())
    if len({cp["id"] for cp in checkpoints}) != len(checkpoints):
        issues.append("チェックポイント ID が重複しています")
    if not steps or not pattern.get("expected"):
        issues.append("刺激またはチェックポイントが未登録")
    valid_steps = set()
    for step in steps.values():
        if (not known(step.get("event")) or not known(step.get("action"))
                or type(step.get("repeat")) is not int or step["repeat"] <= 0):
            issues.append(step["id"] + ": 刺激未確定")
        else:
            valid_steps.add(step["id"])
    requirements = set(pattern.get("requirements", ()))
    viewpoints = set(pattern.get("viewpoints", ()))
    conditions_valid = preconditions_defined(pattern)
    for cp in checkpoints:
        key = cp["id"]
        linked = (conditions_valid and cp.get("stimulusRef") in valid_steps and known(cp.get("expected"))
                  and known(cp.get("timing")) and bool(cp.get("observables"))
                  and all(known(v) for v in cp["observables"]))
        if (cp.get("stimulusRef") not in steps or not known(cp.get("expected"))
                or not known(cp.get("timing"))
                or not cp.get("observables") or not all(known(v) for v in cp["observables"])
                or not cp.get("obligationRefs")):
            issues.append(key + ": 期待値・時点・観測対象・義務の不足")
        for oid in cp.get("obligationRefs", ()):
            ob = obligations.get(oid, {})
            req = model.records.get(ob.get("requirementId"), {})
            acceptance = {a["id"] for a in req.get("acceptance", ())}
            if (req.get("kind") != "Requirement" or model.profile not in profiles(req)
                    or req.get("lifecycle") == "deprecated" or ob.get("lifecycle") == "deprecated"
                    or not linked or ob.get("requirementId") not in requirements
                    or ob.get("viewpoint") not in viewpoints or ob.get("profileId") != model.profile
                    or ob.get("applicability") != "applicable" or not approved(oid)
                    or ob.get("acceptanceId") not in acceptance
                    or ob.get("reviewId") not in (None, model.reviews.get(oid, {}).get("id"))):
                issues.append(key + ": 義務の現行承認または対応が未確認: " + oid)
    # Preserve the checked obligation-to-requirement basis for the
    # implementation workbench, including distinct checkpoint associations.
    obligation_basis = {}
    for oid, ob in sorted(obligations.items()):
        req = model.records.get(ob.get("requirementId"), {})
        obligation_basis[oid] = dict(requirementId=ob.get("requirementId"),
            acceptanceId=ob.get("acceptanceId"), viewpoint=ob.get("viewpoint"),
            revision=ob.get("revision"), reviewId=model.reviews.get(oid, {}).get("id"),
            requirementRevision=req.get("revision"), sourceAnchors=list(req.get("sourceAnchors", ())))
    package = None if issues else dict(kind="VerificationPlanHandoff", patternId=pattern_id,
        revision=pattern["revision"], snapshotId=model.snapshot_id, profileId=model.profile,
        requirements=pattern.get("requirements", []), preconditions=pattern.get("preconditions", []),
        stimulus=pattern["stimulus"], expected=pattern["expected"],
        obligationBasis=obligation_basis, patternReviewId=model.reviews.get(pattern_id, {}).get("id"),
        implementation="unverified", execution="not_run")
    return dict(ready=not issues, issues=issues, package=package)
