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


MUTATION_STATUSES = ("killed", "survived", "equivalent_candidate", "invalid", "timeout", "not_run")
MUTATION_KINDS = ("spec", "rtl")


def classify_mutation(case, baseline, mutant, compiled=True, equivalent_reviewed=False):
    """Mutation status (docs 6). baseline/mutant: dict(result=PASS|FAIL|timeout, failedCheckers=[...]) or None.

    killed only if the baseline PASSes and an expected checker FAILs on a compiled mutant.
    """
    if case.get("mutationKind") not in MUTATION_KINDS:
        return "invalid"
    if baseline is None or mutant is None:
        return "not_run"
    if "timeout" in (baseline.get("result"), mutant.get("result")):
        return "timeout"
    if baseline.get("result") != "PASS" or not compiled:
        return "invalid"
    if mutant.get("result") == "FAIL":
        expected = set(case.get("expectedDetectionRefs") or [])
        return "killed" if expected & set(mutant.get("failedCheckers") or []) else "survived"
    if mutant.get("result") == "PASS":
        return "equivalent_candidate" if equivalent_reviewed else "survived"
    return "invalid"


def mutation_score(statuses, approved_equivalent=()):
    """killed / approved valid non-equivalent mutations; unresolved ones are listed and block completion."""
    excluded = set(approved_equivalent)
    killed = denom = 0
    unresolved = []
    for mid, s in sorted(statuses.items()):
        if s == "invalid" or (mid in excluded and s == "equivalent_candidate"):
            continue
        if s in ("killed", "survived"):
            denom += 1
            killed += s == "killed"
        else:
            unresolved.append(mid)
    return dict(score=killed / denom if denom else None, killed=killed, denominator=denom,
                unresolved=unresolved, complete=not unresolved and denom > 0,
                note="finite mutation set; not proof of complete detection capability")


def quality_metrics(universe, patterns, mutation=None):
    """Separate indicators (docs 7), no aggregate score. Not-run or unknown values are None."""
    universe = set(universe)
    covered = set()
    for p in patterns:
        covered |= valid_covers(p) & universe
    units = {p.get("costUnit") for p in patterns}
    cost = None
    if len(units) == 1 and None not in units and all("cost" in p for p in patterns):
        cost = dict(total=sum(p["cost"] for p in patterns), unit=units.pop())
    return dict(obligationCoverage=len(covered) / len(universe) if universe else None,
                unhandledCount=len(universe - covered), unhandled=sorted(universe - covered),
                mutationScore=mutation_score(mutation)["score"] if mutation is not None else None,
                executionCost=cost)
