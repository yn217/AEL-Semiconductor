"""Pattern relation and reduction candidates (docs/verification-pattern-reduction-contract.md).

Finite, caller-supplied sets only. No solver is run; missing or unresolved
input yields "unknown". Results are candidates and never delete a pattern.
"""

EXACT_BASES = ("exact",)
APPROVED_BASES = ("approved_equivalence", "approved_inclusion")
SCOPE_FIELDS = ("snapshotId", "profileId", "scopeDigest", "signatureVersion",
                "assumptionDigest", "checkerSemanticsVersion")


def _finite(value):
    if isinstance(value, (set, frozenset, list, tuple)):
        return frozenset(value)
    return None


def classify_stimulus(left, right, legal=None):
    """Relation of stimulus sets L and R inside the legal region (docs 3)."""
    ls, rs = _finite(left), _finite(right)
    if ls is None or rs is None:
        return dict(result="unknown", reason="unresolved stimulus set")
    if legal is not None:
        region = _finite(legal)
        if region is None:
            return dict(result="unknown", reason="unresolved legal region")
        ls, rs = ls & region, rs & region
    if not ls or not rs:
        return dict(result="empty", reason="empty pattern diagnostic",
                    emptySides=[n for n, s in (("left", ls), ("right", rs)) if not s])
    only_l, only_r, both = ls - rs, rs - ls, ls & rs
    if not both:
        result = "disjoint"
    elif not only_l and not only_r:
        result = "equivalent_candidate"
    elif not only_l:
        result = "left_included_in_right_candidate"
    elif not only_r:
        result = "right_included_in_left_candidate"
    else:
        result = "partial_overlap"
    return dict(result=result, leftOnly=sorted(only_l, key=repr), rightOnly=sorted(only_r, key=repr),
                common=sorted(both, key=repr), scope="stimulus only; not a pattern-level relation")


def scope_mismatch(left_input, right_input):
    """Field names of the comparison scope that differ or are missing."""
    return [f for f in SCOPE_FIELDS
            if not left_input.get(f) or left_input.get(f) != right_input.get(f)]


def checkpoint_matches(a, b):
    """Checkpoint correspondence by identity of every field, never by predicate implication."""
    keys = ("observable", "domain", "edge", "phase", "type", "expected", "condition", "obligationId", "quantifier")
    if any(k not in a or k not in b for k in keys):
        return "unknown"
    return "match" if all(a[k] == b[k] for k in keys) else "mismatch"


def _valid_cover(entry):
    """Return the covered key if the entry counts as a current, approved correspondence."""
    if isinstance(entry, str):
        return entry
    basis = entry.get("basis")
    if entry.get("stale") or not entry.get("key"):
        return None
    if basis in EXACT_BASES:
        return entry["key"]
    if basis in APPROVED_BASES and entry.get("approved") is True:
        if basis == "approved_inclusion" and entry.get("executionGuaranteed") is not True:
            return None
        return entry["key"]
    return None


def valid_covers(pattern):
    return {k for k in (_valid_cover(e) for e in pattern.get("covers", [])) if k is not None}


def greedy_reduce(universe, patterns, mandatory=()):
    """Cover-per-cost greedy; ties by ascending id; stops when no gain. Unapproved covers ignored."""
    by_id = {p["id"]: p for p in patterns}
    left, selected = set(universe), []
    for pid in mandatory:
        if pid not in by_id:
            raise ValueError("mandatory pattern not found: %s" % pid)
        selected.append(pid)
        left -= valid_covers(by_id[pid])
    while left:
        best, best_n = None, 0
        for p in patterns:
            if p["id"] in selected:
                continue
            cost = p.get("cost")
            if not isinstance(cost, int) or isinstance(cost, bool) or cost <= 0:
                raise ValueError("cost must be a positive integer: %s" % p["id"])
            n = len(valid_covers(p) & left)
            if not n:
                continue
            if best is None or n * best["cost"] > best_n * cost or (
                    n * best["cost"] == best_n * cost and p["id"] < best["id"]):
                best, best_n = p, n
        if best is None:
            break
        selected.append(best["id"])
        left -= valid_covers(best)
    return dict(selected=selected, remaining=sorted(left))


def build_merge_proposal(proposal_id, remove_ids, survivor_ids, patterns, scope_digest):
    """MergeProposal candidate. approvable only when no removed target lacks a valid survivor cover."""
    by_id = {p["id"]: p for p in patterns}
    missing = [i for i in list(remove_ids) + list(survivor_ids) if i not in by_id]
    if missing:
        return dict(id=proposal_id, status="unknown", diagnostics=["unresolved pattern: " + i for i in missing])
    targets = sorted(set().union(*[valid_covers(by_id[i]) for i in remove_ids])) if remove_ids else []
    profiles = {by_id[i].get("profileId") for i in list(remove_ids) + list(survivor_ids)}
    diagnostics = ["profile differs; no silent merge"] if len(profiles) > 1 else []
    mappings, unmatched = [], []
    for key in targets:
        found = next((s for s in sorted(survivor_ids) if key in valid_covers(by_id[s])), None)
        if found and not diagnostics:
            mappings.append(dict(target=key, survivor=found))
        else:
            unmatched.append(key)

    def cost(ids):
        return sum(by_id[i].get("cost", 0) for i in ids)

    return dict(id=proposal_id, status="ok", sourcePatternRefs=sorted(remove_ids),
                survivorRefs=sorted(survivor_ids), scopeDigest=scope_digest,
                obligationMappings=mappings, unmatchedTargets=unmatched,
                estimatedCostBefore=cost(list(remove_ids) + list(survivor_ids)),
                estimatedCostAfter=cost(survivor_ids), diagnostics=diagnostics,
                approvable=not unmatched and not diagnostics,
                note="plan only; executed evidence of removed patterns is not carried over")


def detection_regressions(before, after):
    """Mutation ids killed before reduction that are not killed after (blocks approval)."""
    return sorted(m for m, s in before.items() if s == "killed" and after.get(m) != "killed")


MUTATION_KINDS = ("rtl", "spec")
MUTATION_STATES = ("killed", "survived", "equivalent_candidate", "invalid", "timeout", "not_run")


def classify_mutation(case, baseline, mutant):
    """Mutation state (docs 6). baseline/mutant: {status: PASS|FAIL|compile_error|timeout|not_run, failedCheckers: [...]}."""
    if not case.get("id") or case.get("mutationKind") not in MUTATION_KINDS:
        return dict(id=case.get("id"), state="invalid", reason="mutation case or kind unresolved")
    if not case.get("baselineDigest") or not case.get("mutatedArtifactDigest"):
        return dict(id=case["id"], state="invalid", reason="artifact digest unresolved")
    b, m = (baseline or {}).get("status"), (mutant or {}).get("status")
    if "timeout" in (b, m):
        return dict(id=case["id"], state="timeout")
    if b in (None, "not_run") or m in (None, "not_run"):
        return dict(id=case["id"], state="not_run")
    if b != "PASS":
        return dict(id=case["id"], state="invalid", reason="baseline control did not PASS; experiment void")
    if m == "compile_error":
        return dict(id=case["id"], state="invalid", reason="compile failure is never killed")
    if m == "PASS":
        state = "equivalent_candidate" if case.get("equivalentCandidate") else "survived"
        return dict(id=case["id"], state=state)
    if m != "FAIL":
        return dict(id=case["id"], state="invalid", reason="unknown mutant status")
    intended = set(case.get("expectedDetectionRefs") or [])
    failed = set(mutant.get("failedCheckers") or [])
    if intended and intended & failed:
        return dict(id=case["id"], state="killed")
    return dict(id=case["id"], state="survived",
                reason="failed, but not by an intended checker" if intended else "no expectedDetectionRefs")


def mutation_score(results, approved_equivalent=()):
    """score = killed / approved valid non-equivalent mutants; null when the denominator is 0. Unjudged mutants are counted apart."""
    approved = set(approved_equivalent)
    counts = {s: 0 for s in MUTATION_STATES}
    denominator = killed = unjudged = 0
    for r in results:
        counts[r["state"]] += 1
        if r["state"] == "equivalent_candidate" and r["id"] in approved:
            continue
        if r["state"] in ("killed", "survived"):
            denominator += 1
            killed += r["state"] == "killed"
        else:
            unjudged += 1
    return dict(score=killed / denominator if denominator else None, killed=killed, denominator=denominator,
                counts=counts, unjudged=unjudged, complete=unjudged == 0,
                note="finite mutant set; not proof of complete detection")


def quality_metrics(values):
    """Separate metrics; unexecuted or missing values stay null and are never combined."""
    names = ("obligationMappingRate", "evidenceResolutionRate", "conditionSplitRate", "observationMappingRate",
             "falseAlarmRate", "mutationScore", "unprocessedCount", "executionCost")
    out = {n: values.get(n) for n in names}
    out["combinedScore"] = None
    return out


def reduction_gate(proposal, before, after):
    """Approval gate: no unmatched targets and no detection regression (docs 4, 6)."""
    reasons = []
    if proposal.get("status") != "ok" or not proposal.get("approvable"):
        reasons.append("proposal not approvable")
    reasons += ["detection regression: " + m for m in detection_regressions(before, after)]
    return dict(approvable=not reasons, reasons=sorted(set(reasons)))
