"""MergeProposal for verification-pattern equivalence (docs/82 section 7.3).

Pure functions: proposals and approvals never mutate their inputs.
"""
import copy

STATES = ("proposed", "approved", "rejected")


def _ids(value, name):
    if (not isinstance(value, list) or not value
            or not all(isinstance(x, str) and x for x in value)
            or len(set(value)) != len(value)):
        raise ValueError(name + " must be a non-empty list of unique ids")
    return list(value)


def create_merge_proposal(proposal_id, survivor_id, source_ids, obligation_map,
                          old_evidence=(), impact_links=(), profile_id=None,
                          semantic_version=None):
    """Build a proposal. Gaps are reported in `unresolved`, never guessed."""
    if not isinstance(proposal_id, str) or not proposal_id:
        raise ValueError("proposal_id is required")
    if not isinstance(survivor_id, str) or not survivor_id:
        raise ValueError("survivor_id is required")
    sources = _ids(source_ids, "source_ids")
    if survivor_id in sources:
        raise ValueError("survivor must not be listed as a replaced source")
    mapping = []
    for item in obligation_map:
        if not (isinstance(item, dict) and item.get("sourceId") in sources
                and item.get("sourceObligation") and item.get("survivorExpectation")):
            raise ValueError("Invalid obligation/expectation mapping")
        mapping.append(dict(sourceId=item["sourceId"],
                            sourceObligation=item["sourceObligation"],
                            survivorExpectation=item["survivorExpectation"]))
    evidence = []
    for item in old_evidence:
        if not (isinstance(item, dict) and item.get("sourceId") in sources
                and item.get("ref")):
            raise ValueError("Invalid old evidence")
        evidence.append(dict(sourceId=item["sourceId"], ref=item["ref"]))
    links = []
    for item in impact_links:
        if not (isinstance(item, dict) and item.get("ref")):
            raise ValueError("Invalid impact link")
        links.append(dict(ref=item["ref"], kind=item.get("kind")))
    unresolved = []
    covered = {m["sourceId"] for m in mapping}
    for source in sources:
        if source not in covered:
            unresolved.append(dict(sourceId=source, reason="no obligation/expectation mapping"))
    if not profile_id:
        unresolved.append(dict(reason="profile_id unknown"))
    if not semantic_version:
        unresolved.append(dict(reason="semantic_version unknown"))
    return dict(id=proposal_id, state="proposed", survivorId=survivor_id,
                sourceIds=sources, obligationMap=mapping, oldEvidence=evidence,
                impactLinks=links, profileId=profile_id,
                semanticVersion=semantic_version, unresolved=unresolved)


def new_catalog(pattern_ids):
    return dict(patterns={p: dict(status="active") for p in pattern_ids},
                aliases={}, replacements=[], history=[], legacyEvidence=[])


def approve(proposal, catalog, approver, catalog_profile_id=None,
            catalog_semantic_version=None):
    """Return (new_catalog, new_proposal). Raises ValueError on refusal."""
    if proposal.get("state") != "proposed":
        raise ValueError("Proposal is not pending")
    if not isinstance(approver, dict) or approver.get("kind") != "human" or not approver.get("id"):
        raise ValueError("Merge requires approval by a human reviewer")
    if proposal["unresolved"]:
        raise ValueError("Proposal has unresolved items")
    if (catalog_profile_id != proposal["profileId"]
            or catalog_semantic_version != proposal["semanticVersion"]):
        raise ValueError("Profile or semantic version mismatch")
    patterns = catalog["patterns"]
    for pid in [proposal["survivorId"]] + proposal["sourceIds"]:
        if patterns.get(pid, {}).get("status") != "active":
            raise ValueError("Pattern is not active: " + pid)
    result = copy.deepcopy(catalog)
    survivor = proposal["survivorId"]
    for source in proposal["sourceIds"]:
        result["patterns"][source] = dict(status="superseded", supersededBy=survivor)
        result["aliases"][source] = survivor
        result["replacements"].append(dict(
            proposalId=proposal["id"], from_=source, to=survivor,
            obligationMap=[m for m in proposal["obligationMap"] if m["sourceId"] == source]))
    for item in proposal["oldEvidence"]:
        result["legacyEvidence"].append(dict(
            ref=item["ref"], sourceId=item["sourceId"], survivorId=survivor,
            migratedToSurvivor=False))
    result["history"].append(dict(event="merge_approved", proposalId=proposal["id"],
                                  approver=approver["id"], survivorId=survivor,
                                  sourceIds=list(proposal["sourceIds"]),
                                  impactLinks=copy.deepcopy(proposal["impactLinks"])))
    approved = dict(proposal, state="approved", approvedBy=approver["id"])
    return result, approved


def reject(proposal, reviewer):
    if proposal.get("state") != "proposed":
        raise ValueError("Proposal is not pending")
    if not isinstance(reviewer, dict) or reviewer.get("kind") != "human" or not reviewer.get("id"):
        raise ValueError("Rejection requires a human reviewer")
    return dict(proposal, state="rejected", rejectedBy=reviewer["id"])


def resolve(catalog, pattern_id):
    """Follow aliases to the surviving id; unknown ids return None."""
    seen = set()
    while pattern_id in catalog["aliases"]:
        if pattern_id in seen:
            return None
        seen.add(pattern_id)
        pattern_id = catalog["aliases"][pattern_id]
    return pattern_id if pattern_id in catalog["patterns"] else None
