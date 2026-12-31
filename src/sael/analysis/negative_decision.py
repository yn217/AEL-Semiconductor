"""Negative-decision (NO_REQUIREMENT / NOT_APPLICABLE) evidence checks, candidate (SEC-015).

Pure checks. Nothing here calls an AI, approves a decision or edits a source. Field names,
reason codes and states are candidates; existing disposition/approval contracts take priority.
"""
from collections import Counter

NEGATIVE = ("NO_REQUIREMENT", "NOT_APPLICABLE")
SCOPES = ("LOCAL_OCCURRENCE", "IP_WIDE")
REASONS = {"NO_LOCAL_NORMATIVE_STATEMENT", "DESCRIPTIVE_ONLY", "DEFINITION_ONLY", "EXPLICIT_EXCLUSION",
           "PROFILE_EXCLUSION", "IP_FEATURE_ABSENT", "REFERENCE_UNRESOLVED", "SOURCE_UNREADABLE",
           "SEARCH_INCOMPLETE", "AMBIGUOUS_SCOPE", "CONFLICTING_EVIDENCE", "OTHER"}
REVIEW_REQUIRED_REASONS = {"OTHER", "DEFINITION_ONLY"}
REQUIRED = ("obligationId", "occurrenceId", "perspectiveId", "perspectiveRevision", "disposition",
            "negativeDecision", "reviewState")
ND_REQUIRED = ("scope", "reasonCode", "reason", "evidenceRefs", "searchedOccurrenceRefs",
               "unresolvedReferenceRefs", "applicabilityRuleRef")
STATES = {"PROPOSED", "VALIDATED", "REVIEW_PENDING", "APPROVED", "REJECTED", "NEEDS_CONTEXT", "REOPENED",
          "INVALID", "STALE"}
TRANSITIONS = {
    "PROPOSED": {"VALIDATED", "INVALID", "STALE"},
    "VALIDATED": {"REVIEW_PENDING", "STALE"},
    "REVIEW_PENDING": {"APPROVED", "REJECTED", "NEEDS_CONTEXT", "STALE"},
    "NEEDS_CONTEXT": {"REVIEW_PENDING", "REOPENED", "STALE"},
    "APPROVED": {"REOPENED", "STALE"},
    "REJECTED": {"REOPENED", "STALE"},
    "REOPENED": {"VALIDATED", "STALE"},
}
DECIDERS = {"human", "approved_rule"}


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def decision_issues(decision, ctx):
    """Structural and evidence issues of one AI-proposed negative decision.

    ctx: occurrences {id: {text, version, unanalyzable?, blankCell?, legendResolved?}},
         perspectives {id: revision}, evidence {id: {occurrenceId, quote}}.
    """
    if not isinstance(decision, dict) or any(k not in decision for k in REQUIRED):
        return ["invalid_schema"]
    nd = decision["negativeDecision"]
    if not isinstance(nd, dict) or any(k not in nd for k in ND_REQUIRED):
        return ["invalid_schema"]
    issues = []
    if decision["disposition"] not in NEGATIVE:
        issues.append("not_negative_disposition")
    if nd["scope"] not in SCOPES:
        issues.append("invalid_scope")
    if nd["reasonCode"] not in REASONS:
        issues.append("invalid_reason_code")
    if decision["reviewState"] != "PENDING":
        issues.append("review_state_set_by_ai")
    if not _nonblank(nd["reason"]):
        issues.append("empty_reason")
    lists = [nd[k] for k in ("evidenceRefs", "searchedOccurrenceRefs", "unresolvedReferenceRefs")]
    if not all(isinstance(v, list) for v in lists):
        return issues + ["invalid_schema"]
    if not nd["evidenceRefs"]:
        issues.append("no_evidence")
    if not nd["searchedOccurrenceRefs"]:
        issues.append("empty_search_scope")
    occ_id = decision["occurrenceId"]
    occ = ctx["occurrences"].get(occ_id)
    if occ is None:
        issues.append("unknown_occurrence")
    elif nd["scope"] == "LOCAL_OCCURRENCE" and occ_id not in nd["searchedOccurrenceRefs"]:
        issues.append("occurrence_not_searched")
    current_rev = ctx["perspectives"].get(decision["perspectiveId"])
    if current_rev is None:
        issues.append("unknown_perspective")
    elif current_rev != decision["perspectiveRevision"]:
        issues.append("perspective_revision_mismatch")
    for ref in nd["evidenceRefs"]:
        ev = ctx["evidence"].get(ref)
        source = ctx["occurrences"].get(ev["occurrenceId"]) if ev else None
        if ev is None or source is None:
            issues.append("unknown_evidence")
        elif ev["occurrenceId"] not in nd["searchedOccurrenceRefs"]:
            issues.append("evidence_outside_search_scope")
        elif not _nonblank(ev["quote"]) or ev["quote"] not in source["text"]:
            issues.append("quote_not_in_source")
    if nd["scope"] == "IP_WIDE" and (nd["unresolvedReferenceRefs"] or nd["reasonCode"] == "SEARCH_INCOMPLETE"):
        issues.append("ip_wide_with_unresolved")
    if decision["disposition"] == "NOT_APPLICABLE" and not nd["applicabilityRuleRef"]:
        issues.append("missing_applicability_rule")
    if occ is not None:
        if occ.get("unanalyzable"):
            issues.append("source_unanalyzable")
        if occ.get("blankCell") and not occ.get("legendResolved"):
            issues.append("blank_cell_legend_unresolved")
    return sorted(set(issues))


def decision_diagnostics(decision):
    """Non-fatal findings that keep the semantic result open."""
    nd = decision["negativeDecision"]
    found = []
    if nd["unresolvedReferenceRefs"]:
        found.append("INSUFFICIENT_CONTEXT")
    if nd["reasonCode"] in REVIEW_REQUIRED_REASONS:
        found.append("REVIEW_REQUIRED_REASON")
    if nd["reasonCode"] in ("SOURCE_UNREADABLE",):
        found.append("UNANALYZABLE")
    return found


def evaluate_condition(node, facts):
    """Three-valued applicability evaluation over a versioned AST. Returns TRUE/FALSE/UNKNOWN/CONFLICT.

    facts: {key: {"value": v, "approved": bool}} or {key: [fact, ...]} (several statements).
    Only approved facts count; AI classification candidates stay UNKNOWN. No code is executed.
    """
    op = node.get("op") if isinstance(node, dict) else None
    if op == "eq":
        entries = facts.get(node["fact"])
        entries = entries if isinstance(entries, list) else ([entries] if entries else [])
        approved = [e["value"] for e in entries if e.get("approved")]
        if not approved:
            return "UNKNOWN"
        if len(set(map(repr, approved))) > 1:
            return "CONFLICT"
        return "TRUE" if approved[0] == node["value"] else "FALSE"
    if op in ("and", "or"):
        parts = [evaluate_condition(c, facts) for c in node["args"]]
        if not parts:
            raise ValueError("empty_args")
        if "CONFLICT" in parts:
            return "CONFLICT"
        decisive, other = ("FALSE", "TRUE") if op == "and" else ("TRUE", "FALSE")
        if decisive in parts:
            return decisive
        return "UNKNOWN" if "UNKNOWN" in parts else other
    if op == "not":
        inner = evaluate_condition(node["arg"], facts)
        return {"TRUE": "FALSE", "FALSE": "TRUE"}.get(inner, inner)
    raise ValueError("unsupported_condition_op")


def applicability_issues(decision, rules, facts):
    """NOT_APPLICABLE needs a rule whose applicability condition evaluates to FALSE."""
    if decision["disposition"] != "NOT_APPLICABLE":
        return []
    rule = rules.get(decision["negativeDecision"]["applicabilityRuleRef"])
    if rule is None:
        return ["unknown_applicability_rule"]
    if rule["perspectiveId"] != decision["perspectiveId"] or rule["perspectiveRevision"] != decision["perspectiveRevision"]:
        return ["rule_perspective_mismatch"]
    result = evaluate_condition(rule["appliesWhen"], facts)
    return [] if result == "FALSE" else ["applicability_" + result.lower()]


def search_trace_status(trace):
    """COMPLETE only when the harness delivered the whole target set; otherwise SEARCH_INCOMPLETE."""
    required = {"deliveredBy", "targetSet", "fetched", "unfetched", "truncated", "topK"}
    if not isinstance(trace, dict) or not required <= trace.keys() or trace.get("deliveredBy") != "harness":
        return "SEARCH_INCOMPLETE"
    if (not all(isinstance(trace[k], (list, tuple, set, frozenset))
                and all(isinstance(v, str) and v.strip() for v in trace[k])
                for k in ("targetSet", "fetched", "unfetched"))
            or not trace["targetSet"] or trace["truncated"] is not False):
        return "SEARCH_INCOMPLETE"
    targets, fetched = set(trace["targetSet"]), set(trace["fetched"])
    if trace["unfetched"] or trace["truncated"] or trace.get("topK") is not None or not targets <= fetched:
        return "SEARCH_INCOMPLETE"
    return "COMPLETE"


def search_outcome(trace, hit_count):
    """Zero hits are NOT_FOUND only; absence is not proven unless the whole scope was checked."""
    if hit_count:
        return "FOUND"
    return "NOT_FOUND" if search_trace_status(trace) == "COMPLETE" else "NOT_FOUND_SEARCH_INCOMPLETE"


def missing_description_status(trace, hit_count, followup, applies=None):
    """Progress of a 'description not found' search; never a formal absence.

    followup: {"relatedChaptersChecked": bool, "externalReferencesChecked": bool, "unresolvedExternalRefs": [...]}.
    applies: applicability condition result (TRUE/FALSE/UNKNOWN/CONFLICT) when the perspective is conditional,
    e.g. the Gray-code description only matters for an asynchronous FIFO.
    UNDEFINED_CANDIDATE is a candidate for the later undefined-specification confirmation (SEC-024), not a decision.
    """
    if applies == "FALSE":
        return "NOT_APPLICABLE_CANDIDATE"
    if applies in ("UNKNOWN", "CONFLICT"):
        return "INSUFFICIENT_CONTEXT"
    outcome = search_outcome(trace, hit_count)
    if outcome != "NOT_FOUND":
        return outcome
    if not (followup.get("relatedChaptersChecked") and followup.get("externalReferencesChecked")):
        return "NOT_FOUND"
    if followup.get("unresolvedExternalRefs"):
        return "INSUFFICIENT_CONTEXT"
    return "UNDEFINED_CANDIDATE"


# Search/diagnostic states are not dispositions; they map to the existing UNCERTAIN disposition.
OPEN_STATES = {"NOT_FOUND", "NOT_FOUND_SEARCH_INCOMPLETE", "UNDEFINED_CANDIDATE", "INSUFFICIENT_CONTEXT",
               "UNANALYZABLE", "AMBIGUOUS", "DEFERRED"}


def to_obligation_result(decision, ctx, scope_id, state="PENDING"):
    """Map a negative decision to the existing SEC-005 obligation result row (extraction_perspectives)."""
    nd = decision["negativeDecision"]
    review = state if state in ("APPROVED", "REJECTED") else "PENDING"
    evidence = []
    for ref in nd["evidenceRefs"]:
        ev = ctx["evidence"].get(ref) or {}
        evidence.append({"quote": ev.get("quote"), "locatorRef": ev.get("locatorRef")})
    row = {"scopeId": scope_id, "occurrenceId": decision["occurrenceId"], "perspectiveId": decision["perspectiveId"],
           "perspectiveRevision": decision["perspectiveRevision"], "processingState": "COMPLETE",
           "disposition": decision["disposition"], "reviewState": review, "requirementRefs": [],
           "sourceEvidence": evidence, "unresolvedReferences": list(nd["unresolvedReferenceRefs"]),
           "reason": nd["reason"]}
    if decision["disposition"] == "NOT_APPLICABLE":
        row["applicableScope"] = nd["applicabilityRuleRef"]
    return row


def open_state_result(obligation, state, reason, unresolved=()):
    """obligation: (scopeId, occurrenceId, perspectiveId, revision). Open states stay UNCERTAIN, never negative."""
    if state not in OPEN_STATES:
        raise ValueError("not_an_open_state")
    scope_id, occurrence_id, perspective_id, revision = obligation
    return {"scopeId": scope_id, "occurrenceId": occurrence_id, "perspectiveId": perspective_id,
            "perspectiveRevision": revision, "processingState": "COMPLETE", "disposition": "UNCERTAIN",
            "reviewState": "PENDING", "requirementRefs": [], "sourceEvidence": [],
            "unresolvedReferences": list(unresolved), "reason": "%s: %s" % (state, reason)}


def is_stale(decision, current):
    """current: {occurrenceVersion, perspectiveRevision, profileDigest, referenceDigest}."""
    return any(decision["basis"].get(k) != current.get(k)
               for k in ("occurrenceVersion", "perspectiveRevision", "profileDigest", "referenceDigest"))


def review_packet(decision, occurrence, perspective, applicability, context):
    """Input for the blind reviewer: no first judgement, reason or disposition."""
    return {"obligationId": decision["obligationId"], "occurrence": occurrence, "perspective": perspective,
            "applicability": applicability, "context": context}


def review_obligation(decision):
    return {"obligationId": decision["obligationId"], "decisionRef": decision["obligationId"],
            "blind": True, "state": "REVIEW_PENDING"}


def compare_review(decision, independent):
    """independent: {"found": bool, "evidenceRefs": [...]}; AI agreement is a comparison, never approval."""
    if independent["found"]:
        return "REQUIREMENT_FOUND"
    if not independent["evidenceRefs"]:
        return "EVIDENCE_INSUFFICIENT"
    return "AGREE"


def transition(entry, new_state, *, actor_kind=None, reason=""):
    """Return a new entry with history preserved. Only a human or an approved rule may approve/reject."""
    if new_state not in STATES or new_state not in TRANSITIONS.get(entry["state"], set()):
        raise ValueError("invalid_transition")
    if new_state in ("APPROVED", "REJECTED") and actor_kind not in DECIDERS:
        raise ValueError("decider_not_authorized")
    history = list(entry.get("history", [])) + [{"from": entry["state"], "to": new_state, "reason": reason}]
    return dict(entry, state=new_state, history=history)


def rediscover_requirement(entry):
    """A rejected/approved negative decision that turns out wrong keeps its history and spawns a candidate."""
    reopened = transition(entry, "REOPENED", reason="requirement_found")
    return reopened, {"kind": "RequirementCandidate", "fromObligationId": entry["obligationId"],
                      "supersedes": list(reopened["history"])}


def _rate(num, den):
    return None if not den else round(100 * num / den, 2)


def coverage(expected, dispositions, negative_states, reasons=()):
    """dispositions: Counter of disposition -> n; negative_states: Counter of review state of negatives.

    The expected denominator is never reduced by NOT_APPLICABLE; zero denominators give None.
    """
    d, reviews = Counter(dispositions), Counter(negative_states)
    if type(expected) is not int or expected < 0 or any(type(n) is not int or n < 0 for n in (*d.values(), *reviews.values())):
        raise ValueError("invalid coverage counts")
    negative = d["NO_REQUIREMENT"] + d["NOT_APPLICABLE"]
    returned = sum(d.values())
    approved, rejected = reviews["APPROVED"], reviews["REJECTED"]
    if returned > expected or sum(reviews.values()) > negative:
        raise ValueError("coverage counts exceed expected obligations")
    return {
        "expected": expected,
        "returnedRate": _rate(returned, expected),
        "negativeCount": negative,
        "negativeDecisionRate": _rate(negative, expected),
        "negativeReviewRate": _rate(approved + rejected, negative),
        "negativeApprovalRate": _rate(approved, negative),
        "negativeRejectionRate": _rate(rejected, negative),
        "negativeRemaining": negative - approved,
        "uncertainRemaining": d["UNCERTAIN"],
        "reasonCounts": dict(Counter(reasons)),
        "warnings": ["HIGH_NEGATIVE_RATE"] if expected and negative / expected > 0.5 else [],
    }
