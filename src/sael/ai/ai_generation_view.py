"""Read-only, requirement-scoped generation workbench projection."""
from ai_verification_generation_model import split_leaf_targets


def page(model, requirement_id, offset=0, limit=100):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid generation window")
    req = model.records.get(requirement_id)
    if not req or req.get("kind") != "Requirement":
        raise ValueError("Requirement not found")
    anchors = [a for a in req.get("sourceAnchors", [])
               if model.records.get(a, {}).get("kind") == "Anchor"
               and model.records.get(model.records[a].get("artifact"), {}).get("artifactKind") == "spec"]
    obligations = [dict(o, sourceAnchorRefs=anchors) for o in model.by_kind.get("VerificationObligation", [])
                   if o.get("requirementId") == requirement_id and o.get("profileId") == model.profile
                   and o.get("lifecycle") != "deprecated"]
    split = split_leaf_targets([req], obligations, model.by_kind.get("InteractionCase", []), model.profile)
    targets = []
    for row in split["targets"]:
        ob, profile, case, expectation, version = row["key"]
        targets.append(dict(targetKey=dict(obligationId=ob, profileId=profile, caseId=case,
                                           expectationId=expectation, viewpointVersion=version),
                            viewpoint=row["viewpoint"], state=row["state"], reason=row["reason"],
                            specAnchors=anchors, specText=req.get("statement", "")))
    return dict(targets=targets[offset:offset + limit], total=len(targets),
                nextOffset=offset + limit if offset + limit < len(targets) else None,
                unresolved=split["unresolved"], mergeCandidates=split["mergeCandidates"],
                results=[], executionAvailable=False)
