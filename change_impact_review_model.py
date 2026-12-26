"""GUI-016 model: impact states, evidence applicability, reuse certificates, coverage."""

IMPACT = {"DIRECT", "INDIRECT", "POTENTIAL", "UNCHANGED_PROVEN", "UNRESOLVED"}
APPLICABILITY = {"CURRENT", "STALE", "PENDING_RECHECK", "REUSE_CANDIDATE", "REUSED_APPROVED", "UNKNOWN"}
CERT_FIELDS = ("oldDigest", "newDigest", "scope", "profile", "dependencySet",
               "ruleVersion", "semanticInvariantBasis", "approval")


def classify_impact(change_id, target_id, path, searched=True):
    """Text equality never proves UNCHANGED_PROVEN; unsearched scope is UNRESOLVED."""
    if not searched:
        return "UNRESOLVED"
    if path is None:
        return "POTENTIAL"
    return "DIRECT" if len(path) <= 1 else "INDIRECT"


def negative_decisions_to_research(old_decisions, new_rule_scopes):
    """Old 'no rule/NA' decisions whose search scope meets a newly added rule are re-explored."""
    scopes = set(new_rule_scopes)
    return sorted(d["id"] for d in old_decisions
                  if d.get("kind") in {"NA", "NO_REQUIREMENT"} and scopes & set(d.get("searchScope", ())))


def validate_certificate(cert):
    problems = [f"missing:{f}" for f in CERT_FIELDS if not cert.get(f)]
    if cert.get("unresolvedScope"):
        problems.append("dependency_incomplete")
    if cert.get("frontier"):
        problems.append("frontier_unresolved")
    return problems


def evidence_applicability(run, invalidated_by=(), certificate=None, current=None):
    """Old evidence stays immutable; only applicability changes. Never FAIL, never inherited PASS."""
    out = dict(runId=run["runId"], recordedStatus=run.get("status"), currentPass=False)
    if certificate is not None:
        problems = validate_certificate(certificate)
        current = current or {}
        if certificate.get("runId") != run["runId"] or not run.get("digest") or certificate.get("oldDigest") != run["digest"]:
            problems.append("run_binding_mismatch")
        for key in ("newDigest", "scope", "profile", "dependencySet", "ruleVersion"):
            current_key = "digest" if key == "newDigest" else key
            if not current.get(current_key) or certificate.get(key) != current[current_key]:
                problems.append("current_binding_mismatch:" + key)
        out["applicability"] = "REUSED_APPROVED" if not problems else "UNKNOWN"
        out["problems"] = problems
        out["currentPass"] = not problems and run.get("status") == "PASS"
    elif invalidated_by:
        out["applicability"] = "STALE"
        out["reasons"] = sorted(invalidated_by)
    else:
        out["applicability"] = "UNKNOWN"
    return out


def _ratio(num, den):
    return None if den == 0 else num / den


def coverage(expected, analyzed, approved, impact_found=(), planned=(), frontier_open=False):
    C, V, A = set(expected), set(analyzed), set(approved)
    found, plan = set(impact_found), set(planned)
    return dict(
        denominator=len(C), analysisRate=_ratio(len(C & V), len(C)),
        approvalRate=_ratio(len(C & A), len(C)), unanalyzed=sorted(C - V),
        impactFound=len(found), planned=len(found & plan), unplanned=sorted(found - plan),
        planRate=_ratio(len(found & plan), len(found)),
        provisional=bool(frontier_open), planRateIsComplete=not frontier_open)


def retest_plan(obligation_sets):
    """Union by (obligation, configuration); the same obligation under another config is distinct."""
    plan = {}
    for item in obligation_sets:
        for ob in item["obligations"]:
            plan.setdefault((ob, item.get("config", "")), set()).add(item["reason"])
    return [dict(obligation=o, config=c, reasons=sorted(r)) for (o, c), r in sorted(plan.items())]
