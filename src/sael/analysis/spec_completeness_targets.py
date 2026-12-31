"""Target-backed specification completeness for docs/83 §7.2.

Counts are derived within one frozen scope. Verification execution and PASS
coverage are deliberately outside this ledger.
"""
from copy import deepcopy
from hashlib import sha256

from .spec_completeness import DIMENSIONS, evaluate, scope_key

STATES = ("queued", "evaluated", "unknown", "blocked", "failed")


def scope_digest(scope):
    """Bind every decision to the complete scope identity, including bounds."""
    return sha256(scope_key(scope).encode("utf-8")).hexdigest()


def _keys(values, label):
    if not isinstance(values, list) or any(not isinstance(k, str) or not k for k in values):
        raise ValueError(label + " must be a list of nonempty target keys")
    return set(values)


def _records(values, label, digest):
    if not isinstance(values, list):
        raise ValueError(label + " must be a list")
    result = {}
    for row in values:
        if (not isinstance(row, dict) or not isinstance(row.get("targetKey"), str)
                or not row["targetKey"] or row.get("scopeDigest") != digest):
            raise ValueError(label + " needs a target key and matching scope digest")
        key = row["targetKey"]
        if key in result and result[key] != row:
            raise ValueError(label + " has conflicting records for " + key)
        result[key] = row
    return result


def _human_approval(review):
    return (isinstance(review, dict) and review.get("state") == "approved"
            and review.get("reviewerKind") == "human"
            and isinstance(review.get("reviewerId"), str) and bool(review["reviewerId"].strip())
            and isinstance(review.get("evidenceRef"), str) and bool(review["evidenceRef"].strip()))


def evaluate_targets(scope, dimensions, *, cursor_exhausted, missing_materials, evidence=None):
    """Evaluate registered targets and exclusion decisions against the frozen plan.

    scope.bounds.dimensions lists the required dimensions. Each dimension has
    plannedKeys (list or null), targets and exclusions. A target carries
    targetKey, scopeDigest, state, applicability, evidenceRef and optional
    review. Exclusions carry targetKey, scopeDigest and a decision in review
    form. Duplicate identical records are idempotent. Evidence is a registry
    keyed by reference. Source records carry scopeDigest and contentDigest;
    evaluation records carry targetKey, scopeDigest and sourceRefs; review and
    exclusion records carry targetKey, scopeDigest, reviewerId and subjectRef.
    Unresolved or stale references never count toward completion.
    """
    digest = scope_digest(scope)
    if evidence is None:
        evidence = {}
    if not isinstance(evidence, dict):
        raise ValueError("evidence must be a reference registry")

    def resolved(ref, kind, key=None):
        record = evidence.get(ref) if isinstance(ref, str) else None
        if not isinstance(record, dict) or record.get("kind") != kind or record.get("scopeDigest") != digest:
            return None
        if key is not None and record.get("targetKey") != key:
            return None
        return record

    def evaluation_evidence(ref, key):
        record = resolved(ref, "evaluation", key)
        refs = record.get("sourceRefs") if record else None
        if not isinstance(refs, list) or not refs or any(not isinstance(r, str) for r in refs):
            return False
        return all((source := resolved(r, "source")) and source.get("origin") == "spec"
                   and source.get("fetched") is True and isinstance(source.get("contentDigest"), str)
                   and bool(source["contentDigest"].strip()) for r in refs)

    def reviewed_evidence(decision, kind, key, subject):
        if not _human_approval(decision):
            return False
        record = resolved(decision["evidenceRef"], kind, key)
        return bool(record and record.get("reviewerId") == decision["reviewerId"]
                    and record.get("subjectRef") == subject)
    required = scope["bounds"].get("dimensions")
    if (not isinstance(required, list) or not required or any(not isinstance(d, str) for d in required)
            or len(set(required)) != len(required)
            or any(d not in DIMENSIONS for d in required)):
        raise ValueError("scope bounds must specify distinct known dimensions")
    if not isinstance(dimensions, dict) or set(dimensions) - set(required):
        raise ValueError("dimensions outside frozen scope")
    rows, ledger = {}, {}
    undecided = 0
    for name in required:
        data = dimensions.get(name)
        if data is None:
            rows[name] = dict(expectedCount=None)
            ledger[name] = dict(reason="dimension not provided")
            continue
        if not isinstance(data, dict) or "plannedKeys" not in data:
            raise ValueError("dimension requires plannedKeys")
        planned = None if data["plannedKeys"] is None else _keys(data["plannedKeys"], "plannedKeys")
        targets = _records(data.get("targets", []), "targets", digest)
        exclusions = _records(data.get("exclusions", []), "exclusions", digest)
        if planned is not None and (set(targets) | set(exclusions)) - planned:
            raise ValueError("target or exclusion outside frozen plan")
        if planned is None and set(exclusions) - set(targets):
            raise ValueError("exclusion must reference a known target")
        approved = {key for key, row in exclusions.items()
                    if reviewed_evidence(row.get("decision"), "exclusion", key, key)}
        pending = set(exclusions) - approved
        evaluated, reviewed, unknown, blocked, failed, undecided_keys = set(), set(), set(), set(), set(), set()
        unresolved_evidence = set()
        for key, row in targets.items():
            state, applicability = row.get("state"), row.get("applicability")
            if state not in STATES or applicability not in ("applicable", "undecided"):
                raise ValueError("invalid target state or applicability")
            if key in approved:
                continue
            if applicability == "undecided":
                undecided_keys.add(key)
                continue
            if state == "evaluated" and evaluation_evidence(row.get("evidenceRef"), key):
                evaluated.add(key)
                review = row.get("review")
                evaluator_kind, evaluator_id = row.get("evaluatorKind"), row.get("evaluatorId")
                independent = (evaluator_kind == "ai" or
                               (evaluator_kind == "human" and isinstance(evaluator_id, str)
                                and bool(evaluator_id.strip()) and isinstance(review, dict)
                                and evaluator_id != review.get("reviewerId")))
                if reviewed_evidence(review, "review", key, row["evidenceRef"]) and independent:
                    reviewed.add(key)
            elif state == "blocked":
                blocked.add(key)
            elif state == "failed":
                failed.add(key)
            elif state in ("unknown", "evaluated"):
                unknown.add(key)
                if state == "evaluated":
                    unresolved_evidence.add(key)
        registered = set(targets) | set(exclusions)
        planned_or_known = planned if planned is not None else registered
        unexplored = planned_or_known - evaluated - approved - unknown - blocked - failed - undecided_keys
        undecided += len(undecided_keys)
        rows[name] = dict(expectedCount=None if planned is None else str(len(planned)),
                          enumeratedCount=str(len(set(targets) | set(exclusions))), evaluatedCount=str(len(evaluated)),
                          reviewedCount=str(len(reviewed)), excludedCount=str(len(exclusions)),
                          excludedApprovedCount=str(len(approved)), unknownCount=str(len(unknown | undecided_keys)),
                          blockedCount=str(len(blocked)), failedCount=str(len(failed)))
        ledger[name] = {k: sorted(v) for k, v in dict(
            registered=registered, unregistered=planned_or_known - registered, unexplored=unexplored,
            unresolvedEvidence=unresolved_evidence, pendingReview=evaluated - reviewed,
            evaluated=evaluated, reviewed=reviewed, approvedExclusions=approved,
            pendingExclusions=pending, unknown=unknown, blocked=blocked, failed=failed,
            undecided=undecided_keys).items()}
    result = evaluate(scope, rows, dict(scopeFixed=scope.get("approvalState") == "approved",
                                        cursorExhausted=cursor_exhausted, missingMaterials=missing_materials,
                                        undecidedApplicability=undecided))
    result.update(scopeDigest=digest, ledger=ledger)
    return deepcopy(result)


def reevaluate_targets(history, scope, dimensions, *, cursor_exhausted, missing_materials, evidence=None):
    """Keep old denominators intact when the frozen scope changes."""
    digest = scope_digest(scope)
    if any(entry["scopeDigest"] == digest for entry in history):
        raise ValueError("scope unchanged: use the current scope evaluation")
    current = evaluate_targets(scope, dimensions, cursor_exhausted=cursor_exhausted,
                               missing_materials=missing_materials, evidence=evidence)
    return [dict(deepcopy(entry), superseded=True) for entry in history] + [dict(current, superseded=False)]
