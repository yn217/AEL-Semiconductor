"""Read-only EXT-142 projection of rejected/deferred design alternatives."""
from copy import deepcopy
from hashlib import sha256
import json

from sael.core.design_decision import read_records, validate


def _key(record):
    return (record["id"], record["revision"])


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def _meaning(decision, alternative):
    # Reasons and identifiers do not by themselves constitute a changed proposal.
    return _digest([" ".join(decision["question"].split()),
                    " ".join(alternative["description"].split())])


def preview_reproposal(history, origin_ref, candidate, alternative_id, origin_scope, candidate_scope,
                       evidence_refs=()):
    """Classify a candidate against a specific historical alternative.

    Scope is supplied as (profile, component, instance path). Text differences
    are candidates for review, not a proof of semantic difference.
    """
    def result(status, reason, **extra):
        return dict(status=status, reason=reason, approvable=False, **extra)

    if (not isinstance(origin_ref, dict) or
            not all(k in origin_ref for k in ("id", "revision", "alternativeId")) or
            not isinstance(history, list) or validate(candidate)):
        return result("unknown", "invalid_candidate_or_reference")
    if (not isinstance(origin_scope, (tuple, list)) or len(origin_scope) != 3 or
            not origin_scope[0] or not origin_scope[1] or origin_scope != candidate_scope):
        return result("unknown", "scope_unconfirmed_or_differs")
    index = {}
    for record in history:
        if validate(record):
            return result("unknown", "invalid_history")
        key = _key(record)
        if key in index:
            return result("history_conflict", "duplicate_revision")
        index[key] = record
    key = (origin_ref["id"], origin_ref["revision"])
    old = index.get(key)
    if not old or old["componentRef"] != origin_scope[1] or candidate["componentRef"] != candidate_scope[1]:
        return result("unknown", "origin_or_component_unresolved")
    old_alt = next((a for a in old["alternatives"] if a["id"] == origin_ref["alternativeId"]), None)
    new_alt = next((a for a in candidate["alternatives"] if a["id"] == alternative_id), None)
    if not old_alt or not new_alt or old_alt["disposition"] not in ("rejected", "deferred"):
        return result("unknown", "alternative_unresolved_or_not_negative")
    if not old_alt["tradeoffs"].strip():
        return result("unknown", "origin_reason_missing")
    origin = dict(ref=deepcopy(origin_ref), disposition=old_alt["disposition"], reason=old_alt["tradeoffs"],
                  decisionDigest=_digest(old), meaningDigest=_meaning(old, old_alt))
    if _key(candidate) in index:
        return result("history_conflict", "candidate_revision_already_exists", origin=origin)
    if _meaning(candidate, new_alt) == origin["meaningDigest"]:
        return result("repeat", "same_normalized_proposal", origin=origin)
    link = candidate.get("supersedesRef")
    if (not link or (link["id"], link["revision"]) != key or
            not isinstance(evidence_refs, (list, tuple)) or not evidence_refs or
            any(not isinstance(r, str) or not r.strip() for r in evidence_refs)):
        return result("needs_context", "changed_candidate_needs_origin_and_evidence", origin=origin)
    rows = read_records(history + [candidate])
    if any(d.get("status") in ("invalid", "unresolved") for d in rows["diagnostics"]):
        return result("history_conflict", "invalid_supersession_chain", origin=origin)
    return result("reproposal_pending_review", "changed_text_requires_human_review", origin=origin,
                  candidate=dict(id=candidate["id"], revision=candidate["revision"], alternativeId=alternative_id,
                                 decisionDigest=_digest(candidate), meaningDigest=_meaning(candidate, new_alt)),
                  evidenceRefs=list(evidence_refs))


def rejection_history(history):
    """Project all negative alternatives, including superseded revisions."""
    rows = read_records(history)
    return dict(entries=[dict(decisionId=row["id"], revision=row["revision"], alternativeId=alt["id"],
                              disposition=alt["disposition"], reason=alt["tradeoffs"], version=row["version"])
                         for row in rows["rows"] for alt in row["alternatives"]
                         if alt["disposition"] in ("rejected", "deferred")],
                diagnostics=rows["diagnostics"])


def review_history_preview(model, origin_review_id, target_id, reason=None, evidence_refs=()):
    """Inspect existing immutable reviews without writing a new review.

    Trace reviews retain their reviewed fields. Other target kinds require
    an unchanged, still-resolvable historical target digest.
    """
    from sael.review import reviews

    ledger = reviews.rejection_ledger(model)
    origin = next((r for r in ledger if r["reviewId"] == origin_review_id), None)
    review = model.records.get(origin_review_id, {})
    target = model.records.get(target_id, {})
    if not origin or not target or review.get("extensions", {}).get("profileId") != model.profile:
        return dict(status="unknown", reason="review_target_or_profile_unresolved", approvable=False)
    try:
        reviews._check_reproposal_scope(model, review, target_id)
    except ValueError as exc:
        return dict(status="unknown", reason=str(exc), approvable=False)
    old_target = model.records.get(origin["targetId"], {})
    if not old_target or old_target.get("kind") != target.get("kind"):
        return dict(status="unknown", reason="target_kind_unresolved", approvable=False)
    if target.get("kind") == "Trace":
        old_fields = review.get("extensions", {}).get("traceReviewBasis", {}).get("fields")
        fields = ("from", "to", "relation", "role", "scope")
        if not isinstance(old_fields, dict) or any(k not in old_fields or k not in target for k in fields):
            return dict(status="unknown", reason="historical_basis_unavailable", approvable=False)
        same = all(old_fields[k] == target[k] for k in fields)
    elif model.target_digest(origin["targetId"]) == review.get("targetDigest"):
        fields = ("statement", "acceptance", "applicability", "profiles", "parent")
        if target.get("kind") != "Requirement":
            return dict(status="unknown", reason="target_semantics_unsupported", approvable=False)
        same = all(old_target.get(k) == target.get(k) for k in fields)
    else:
        return dict(status="unknown", reason="historical_basis_unavailable", approvable=False)
    result = dict(origin=deepcopy(origin), targetId=target_id, targetDigest=model.target_digest(target_id),
                  approvable=False)
    if same:
        return dict(result, status="repeat", reason="same_target_semantics")
    if (not isinstance(reason, str) or not reason.strip() or not isinstance(evidence_refs, (tuple, list))
            or not evidence_refs or any(not isinstance(r, str) or not r.strip() for r in evidence_refs)):
        return dict(result, status="needs_context", reason="change_reason_and_evidence_required")
    return dict(result, status="reproposal_pending_review", reason=reason.strip(), evidenceRefs=list(evidence_refs))
