"""SEC-008: separation of requirement origin, finding kind, review and publication state.

Pure structural checks (no AI, no solver). Nothing here approves, persists or rewrites an
origin; approval never changes origin. A derivation status is only a recorded claim.
"""

ORIGINS = {"EXPLICIT", "DERIVED", "INFERRED", "ASSUMPTION", "EXTERNAL", "PROPOSED"}
FINDING_KINDS = {"GAP_CANDIDATE", "AMBIGUOUS", "CONFLICT"}
REVIEW_STATES = {"PENDING", "APPROVED", "REJECTED", "ON_HOLD"}
PUBLICATION_STATES = {"DRAFT", "PUBLISHED", "STALE"}
SOLVER_STATUS = {"NOT_RUN", "SAT", "UNSAT", "UNKNOWN", "TIMEOUT"}
USES = {"formal_spec", "pass_judgement", "obligation", "assumption_analysis"}

RESOLUTION = {
    "CANDIDATE": {"SEARCHING"},
    "SEARCHING": {"FOUND_ELSEWHERE", "NEEDS_CLARIFICATION", "CONFIRMED_GAP", "NOT_APPLICABLE", "CONFLICT", "DEFERRED"},
    "NEEDS_CLARIFICATION": {"SEARCHING", "CONFIRMED_GAP", "NOT_APPLICABLE", "DEFERRED"},
    "DEFERRED": {"SEARCHING"},
    "CONFLICT": {"SEARCHING"},
    "FOUND_ELSEWHERE": set(), "CONFIRMED_GAP": set(), "NOT_APPLICABLE": set(),
}


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def _items(v):
    return isinstance(v, list) and bool(v)


def _evidence_issues(evidence):
    if not _items(evidence):
        return ["evidence_missing"]
    issues = []
    for e in evidence:
        if not isinstance(e, dict) or not all(_text(e.get(k)) for k in ("occurrenceId", "locatorRef")):
            issues.append("evidence_locator_missing")
        elif not _text(e.get("quote")) or not _text(e.get("revisionId")):
            issues.append("evidence_quote_or_revision_missing")
    return issues


def priority_issues(claim):
    """An exception priority (e.g. Reset over Write) needs source-text evidence; convention or guesses never suffice."""
    if not isinstance(claim, dict) or not all(_text(claim.get(k)) for k in ("winner", "loser")):
        return ["priority_parties_missing"]
    if claim.get("basisKind") != "SOURCE":
        return ["priority_basis_not_source"]
    return ["priority_" + i for i in _evidence_issues(claim.get("basis"))]


def derivation_state(candidate):
    """proven / refuted / vacuous / unresolved. Proven needs UNSAT of P AND NOT Q and satisfiable P."""
    d = candidate.get("derivation") or {}
    if d.get("status") == "SAT":
        return "refuted"
    if d.get("status") != "UNSAT":
        return "unresolved"
    return {"SAT": "proven", "UNSAT": "vacuous"}.get(d.get("premiseStatus"), "unresolved")


def _reaches(requirements, rid, target, seen=frozenset()):
    pending, visited = [rid], set(seen)
    while pending:
        current = pending.pop()
        if current == target:
            return True
        if current in visited:
            continue
        visited.add(current)
        pending.extend((requirements.get(current) or {}).get("premises") or ())
    return False


def derived_issues(candidate, requirements, current_revision=None):
    issues = []
    premises = candidate.get("premises")
    if not _items(premises):
        issues.append("premises_missing")
        premises = []
    elif not all(_text(p) for p in premises) or len(set(premises)) != len(premises):
        issues.append("premises_invalid")
        premises = [p for p in premises if _text(p)]
    d = candidate.get("derivation")
    if not isinstance(d, dict) or not _text(d.get("expression")) or not _text(d.get("method")) \
            or d.get("status") not in SOLVER_STATUS or not isinstance(d.get("assumptionRefs"), list) \
            or d.get("premiseStatus", "NOT_RUN") not in SOLVER_STATUS:
        issues.append("derivation_incomplete")
    elif d["status"] == "UNSAT" and d.get("premiseStatus") == "UNSAT":
        issues.append("vacuous_proof")
    issues += _evidence_issues(candidate.get("sourceEvidence"))
    rev = current_revision or (candidate.get("scope") or {}).get("revisionId")
    for p in premises:
        premise = requirements.get(p)
        if premise is None:
            issues.append("premise_unresolved")
            continue
        if premise.get("reviewState") != "APPROVED":
            issues.append("premise_unapproved")
        if (premise.get("scope") or {}).get("revisionId") != rev:
            issues.append("premise_stale_revision")
        for field in ("ip", "profile"):
            if (premise.get("scope") or {}).get(field) != (candidate.get("scope") or {}).get(field):
                issues.append("premise_scope_mismatch")
    cid = candidate["candidateId"]
    if any(_reaches(requirements, p, cid) for p in premises):
        issues.append("premise_cycle")
    return list(dict.fromkeys(issues))


def candidate_issues(candidate, requirements=None, current_revision=None):
    """Structural issues for one requirement candidate. `requirements` maps id -> candidate."""
    requirements = requirements or {}
    if not isinstance(candidate, dict) or not _text(candidate.get("candidateId")):
        return ["invalid_candidate"]
    origin = candidate.get("origin")
    if origin not in ORIGINS:
        return ["unknown_origin"]
    issues = []
    if candidate.get("reviewState") not in REVIEW_STATES:
        issues.append("invalid_reviewState")
    if candidate.get("publicationState") not in PUBLICATION_STATES:
        issues.append("invalid_publicationState")
    scope = candidate.get("scope")
    if not isinstance(scope, dict) or not all(_text(scope.get(k)) for k in ("ip", "profile", "revisionId")):
        issues.append("scope_missing")
    if origin == "EXPLICIT":
        evidence = candidate.get("sourceEvidence")
        issues += _evidence_issues(evidence)
        stated = [e["normalized"] for e in evidence or [] if isinstance(e, dict) and "normalized" in e]
        if "normalized" in candidate and candidate["normalized"] not in stated:
            issues.append("not_stated_by_source")
    elif origin == "DERIVED":
        issues += derived_issues(candidate, requirements, current_revision)
    elif origin == "INFERRED":
        if not _text(candidate.get("reasoning")):
            issues.append("reasoning_missing")
        if not _items(candidate.get("alternativeInterpretations")):
            issues.append("alternatives_missing")
        issues += _evidence_issues(candidate.get("sourceEvidence"))
    elif origin == "ASSUMPTION":
        a = candidate.get("assumption")
        if not isinstance(a, dict) or not all(_text(a.get(k)) for k in ("setBy", "purpose", "appliesTo", "expires")):
            issues.append("assumption_fields_missing")
    elif origin == "EXTERNAL":
        x = candidate.get("external")
        if not isinstance(x, dict) or not all(_text(x.get(k)) for k in ("standard", "version", "clause")):
            issues.append("external_fields_missing")
        elif not _text(x.get("adoptedProfile")):
            issues.append("external_adoption_unconfirmed")
    elif origin == "PROPOSED":
        if not all(_text(candidate.get(k)) for k in ("rationale", "impact")) or not _items(candidate.get("alternatives")):
            issues.append("proposal_fields_missing")
    if "priority" in candidate:
        issues += priority_issues(candidate["priority"])
    return issues


def change_origin(candidate, new_origin):
    """Origin is never rewritten by approval or proof; same origin is returned, otherwise raises."""
    if new_origin != candidate.get("origin"):
        raise ValueError("origin_is_immutable")
    return new_origin


def use_issues(candidate, use, requirements=None, current_revision=None):
    """Why a candidate may not be used for `use`; an empty list means allowed."""
    if use not in USES:
        return ["unknown_use"]
    issues = candidate_issues(candidate, requirements, current_revision)
    if issues:
        return ["invalid_candidate"] + issues
    origin, approved = candidate["origin"], candidate["reviewState"] == "APPROVED"
    if candidate["publicationState"] == "STALE":
        return ["stale"]
    if use == "assumption_analysis":
        return [] if approved or origin == "ASSUMPTION" else ["not_approved"]
    if origin == "ASSUMPTION":
        return ["assumption_not_formal"]
    if origin == "EXTERNAL" and "external_adoption_unconfirmed" in issues:
        return ["external_adoption_unconfirmed"]
    if not approved:
        return ["not_approved"]
    if origin == "DERIVED" and derivation_state(candidate) != "proven":
        return ["derivation_not_proven"]
    if use == "obligation":
        return [] if origin in ("EXPLICIT", "DERIVED", "EXTERNAL") else ["origin_not_formal"]
    if candidate["publicationState"] != "PUBLISHED":
        return ["not_published"]
    allowed = ("EXPLICIT", "DERIVED", "EXTERNAL")
    return [] if origin in allowed else ["origin_not_formal"]


def analysis_label(candidates):
    """Results that rely on any ASSUMPTION are conditional, never plain PASS."""
    return "ASSUMPTION_CONDITIONAL" if any(c.get("origin") == "ASSUMPTION" for c in candidates) else "FORMAL"


def stale_ids(candidates, current):
    """Ids made STALE by a changed revision, profile, standard version or any stale premise.

    `current` = {"revisionId", "profile", "standardVersions": {standard: version}}.
    """
    candidates = list(candidates)
    stale, dependents = set(), {}
    for c in candidates:
        s, x = c.get("scope") or {}, c.get("external") or {}
        for premise in c.get("premises") or ():
            dependents.setdefault(premise, []).append(c["candidateId"])
        known = current.get("standardVersions", {}).get(x.get("standard"))
        if s.get("revisionId") != current.get("revisionId") or s.get("profile") != current.get("profile") \
                or (known is not None and known != x.get("version")):
            stale.add(c["candidateId"])
    pending = list(stale)
    while pending:
        for dependent in dependents.get(pending.pop(), ()):
            if dependent not in stale:
                stale.add(dependent)
                pending.append(dependent)
    return sorted(stale)


def finding_issues(finding):
    if not isinstance(finding, dict) or not _text(finding.get("findingId")):
        return ["invalid_finding"]
    issues = []
    if finding.get("kind") not in FINDING_KINDS:
        issues.append("unknown_kind")
    if finding.get("resolutionState") not in RESOLUTION:
        issues.append("invalid_resolution_state")
    if not _text(finding.get("question")):
        issues.append("question_missing")
    for key in ("sourceEvidence", "searchedScopes", "unresolvedReferences", "alternativeInterpretations",
                "relatedRequirementRefs"):
        if not isinstance(finding.get(key), list):
            issues.append(key + "_missing")
    if finding.get("kind") == "AMBIGUOUS" and len(finding.get("alternativeInterpretations") or ()) < 2:
        issues.append("interpretations_missing")
    if finding.get("kind") == "CONFLICT" and len(finding.get("sourceEvidence") or ()) < 2:
        issues.append("conflict_evidence_missing")
    if "priorityDecision" in finding:
        issues += priority_issues(finding["priorityDecision"])
    return issues


def transition_issues(finding, new_state, human_review=None, found_in=None):
    """Check a gap state transition. An empty search result alone never confirms a gap."""
    old = finding.get("resolutionState")
    if new_state not in RESOLUTION or old not in RESOLUTION:
        return ["invalid_resolution_state"]
    if new_state not in RESOLUTION[old]:
        return ["transition_not_allowed"]
    issues = []
    if new_state == "CONFIRMED_GAP":
        if not finding.get("searchedScopes"):
            issues.append("search_scope_missing")
        if finding.get("unresolvedReferences"):
            issues.append("unresolved_references")
        if not isinstance(human_review, dict) or not _text(human_review.get("reviewer")) \
                or human_review.get("scopesConfirmed") is not True:
            issues.append("human_review_missing")
    if new_state == "FOUND_ELSEWHERE" and _evidence_issues(found_in):
        issues.append("found_evidence_missing")
    return issues


def advance(finding, new_state, human_review=None, found_in=None):
    """Return a new finding with the transition appended to its history; raises on any issue."""
    issues = transition_issues(finding, new_state, human_review, found_in)
    if issues:
        raise ValueError(issues[0])
    out = dict(finding, resolutionState=new_state)
    out["history"] = list(finding.get("history") or []) + [
        {"from": finding["resolutionState"], "to": new_state, "review": human_review, "foundIn": found_in}]
    if found_in:
        out["sourceEvidence"] = list(finding.get("sourceEvidence") or []) + list(found_in)
    return out


FILTERS = {
    "explicit_only": lambda c: c["origin"] == "EXPLICIT",
    "inferred_only": lambda c: c["origin"] == "INFERRED",
    "evidence_missing": lambda c: any(i.startswith("evidence_") for i in candidate_issues(c)),
    "unproven": lambda c: c["origin"] == "DERIVED" and derivation_state(c) != "proven",
    "stale": lambda c: c.get("publicationState") == "STALE",
}


def filter_candidates(candidates, name):
    return [c for c in candidates if FILTERS[name](c)]
