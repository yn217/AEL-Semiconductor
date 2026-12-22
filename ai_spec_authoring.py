"""docs/79 section 7.3: processing order and refutation rules for AI spec authoring (sidecar candidates only)."""
import hashlib
import re

STAGES = ("inventory", "chapter_assignment", "glossary", "requirement_extraction",
          "decision_tbd_split", "chapter_generation", "reference_type_check",
          "independent_review", "cross_chapter_check", "human_review")
DECISION_STATUS = ("open", "proposed", "decided", "deferred")
_UNDEFINED_VALUE = re.compile(r"(?<![A-Za-z0-9_])(?:\d*'[sS]?[bBhHdDoO])?[xXzZ?]+(?![A-Za-z0-9_])")


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def next_stage(completed):
    """Stages run strictly in order; returns next stage or None when finished."""
    completed = list(completed)
    if completed != list(STAGES[:len(completed)]):
        raise ValueError("stages must be completed in order without gaps")
    return STAGES[len(completed)] if len(completed) < len(STAGES) else None


def advance(completed, stage):
    if stage not in STAGES:
        raise ValueError(f"unknown stage: {stage}")
    expected = next_stage(completed)
    if stage != expected:
        raise ValueError(f"stage {stage} requested but {expected} is next")
    return list(completed) + [stage]


def regenerate(approved, candidates):
    """Approved requirement IDs are never replaced; differing text becomes a baseDigest diff."""
    new, changes = [], []
    for cand in candidates:
        rid, text = cand["id"], cand["text"]
        if rid not in approved:
            new.append(cand)
        elif digest(approved[rid]["text"]) != digest(text):
            changes.append({"requirementId": rid, "baseDigest": digest(approved[rid]["text"]),
                            "proposedText": text, "state": "proposed"})
    return {"approved": dict(approved), "newCandidates": new, "changeProposals": changes}


def apply_change(approved, change, approver=None):
    rid = change["requirementId"]
    if rid not in approved:
        raise ValueError("unknown requirement")
    if not approver:
        raise PermissionError("change requires human approval")
    if digest(approved[rid]["text"]) != change.get("baseDigest"):
        raise ValueError("baseDigest mismatch: stale change")
    out = dict(approved)
    out[rid] = {**approved[rid], "text": change["proposedText"]}
    return out


def apply_source_edit(*_args, **_kwargs):
    raise PermissionError("source editing is out of MVP scope (67); sidecar candidates only")


def check_candidate(cand):
    """Return diagnostics; design proposals without source evidence are never confirmed."""
    diags = []
    if cand.get("origin") == "design_proposal":
        if cand.get("state") in ("confirmed", "approved") or cand.get("value_confirmed"):
            diags.append("design_proposal_auto_confirmed")
    elif not cand.get("sourceUnitRefs"):
        diags += ["missing_source_evidence", "unknown"]
    if _UNDEFINED_VALUE.search(cand.get("text", "")) and not cand.get("tbd"):
        diags.append("undefined_x_z_must_stay_tbd")
    return diags


def classify_x_z(text):
    return "TBD" if _UNDEFINED_VALUE.search(text) else "none"


def transition_decision(item, status, actor=None):
    if status not in DECISION_STATUS:
        raise ValueError(f"unknown status: {status}")
    if status == "decided" and not actor:
        raise PermissionError("decided requires designer decision actor")
    out = dict(item, status=status)
    if actor:
        out["decisionActor"] = actor
    return out


def review_rule_change(existing_rule, alternative, existing_ref):
    """An alternative overriding an existing rule becomes an open design decision."""
    if alternative == existing_rule:
        return {"kind": "none"}
    return {"kind": "decision", "decision": {
        "question": f"Change existing rule {existing_ref}?", "alternatives": [existing_rule, alternative],
        "affectedRequirementRefs": [existing_ref], "status": "open"}}
