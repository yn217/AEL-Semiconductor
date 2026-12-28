"""Read-only, requirement-scoped generation workbench projection."""
from ai_verification_generation_model import split_leaf_targets


def _spec_anchor(model, ref):
    return (model.records.get(ref, {}).get("kind") == "Anchor"
            and model.records.get(model.records[ref].get("artifact"), {}).get("artifactKind") == "spec")


def page(model, requirement_id, offset=0, limit=100):
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid generation window")
    req = model.records.get(requirement_id)
    if not req or req.get("kind") != "Requirement":
        raise ValueError("Requirement not found")
    own_anchors = {}
    obligations = []
    for o in model.by_kind.get("VerificationObligation", []):
        if o.get("requirementId") != requirement_id or o.get("profileId") != model.profile or o.get("lifecycle") == "deprecated":
            continue
        own_anchors[o["id"]] = [a for a in o.get("sourceAnchorRefs") or [] if _spec_anchor(model, a)]
        obligations.append(dict(o, sourceAnchorRefs=own_anchors[o["id"]]))
    split = split_leaf_targets([req], obligations, model.by_kind.get("InteractionCase", []), model.profile)
    targets = []
    for row in split["targets"]:
        ob, profile, case, expectation, version = row["key"]
        targets.append(dict(targetKey=dict(obligationId=ob, profileId=profile, caseId=case,
                                           expectationId=expectation, viewpointVersion=version),
                            viewpoint=row["viewpoint"], state=row["state"], reason=row["reason"],
                            specAnchors=own_anchors.get(ob, []), specText=req.get("statement", "")))
    return dict(targets=targets[offset:offset + limit], total=len(targets),
                nextOffset=offset + limit if offset + limit < len(targets) else None,
                unresolved=split["unresolved"], mergeCandidates=split["mergeCandidates"],
                results=[], executionAvailable=False)
