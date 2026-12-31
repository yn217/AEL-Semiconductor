"""Pattern relation and reduction candidates (docs/verification-pattern-reduction-contract.md).

Finite, caller-supplied sets only. No solver is run; missing or unresolved
input yields "unknown". Results are candidates and never delete a pattern.
"""

import hashlib
import json

EXACT_BASES = ("exact",)
APPROVED_BASES = ("approved_equivalence", "approved_inclusion")
SCOPE_FIELDS = ("snapshotId", "profileId", "scopeDigest", "signatureVersion",
                "assumptionDigest", "checkerSemanticsVersion")


INPUT_FIELDS = ("leftRef", "rightRef") + SCOPE_FIELDS
UNJUDGED_STATUSES = ("timeout", "unsupported", "unknown")
COMBINE_GUARD_FIELDS = ("profileId", "signatureVersion", "resetAssumption", "transactionId",
                        "resourceCoordinate", "terminationCondition")


def _digest(pattern):
    return hashlib.sha256(json.dumps(pattern, sort_keys=True, default=str).encode()).hexdigest()


def _finite(value):
    if isinstance(value, (set, frozenset, list, tuple)):
        if any(type(v) not in (str, int, bool) for v in value):
            return None  # Structured stimuli require an explicit typed comparison.
        return frozenset((type(v).__name__, v) for v in value)
    return None


def _unjudged(value):
    return isinstance(value, dict) and value.get("status") in UNJUDGED_STATUSES


def validate_comparison_input(inp):
    """PatternComparisonInput check (docs 2): missing/empty required fields are unresolved -> unknown."""
    if not isinstance(inp, dict):
        return dict(result="unknown", unresolved=list(INPUT_FIELDS))
    missing = [f for f in INPUT_FIELDS if not inp.get(f)]
    if not missing and inp["leftRef"] == inp["rightRef"]:
        return dict(result="unknown", unresolved=[], reason="leftRef and rightRef are identical")
    return dict(result="unknown" if missing else "ok", unresolved=missing)


def classify_stimulus(left, right, legal=None):
    """Relation of stimulus sets L and R inside the legal region (docs 3)."""
    if _unjudged(left) or _unjudged(right) or _unjudged(legal):
        return dict(result="unknown", reason="timeout/unsupported query is unjudged")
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
    def values(items):
        return [v for _, v in sorted(items, key=repr)]
    return dict(result=result, leftOnly=values(only_l), rightOnly=values(only_r),
                common=values(both), scope="stimulus only; not a pattern-level relation")


def scope_mismatch(left_input, right_input):
    """Field names of the comparison scope that differ or are missing."""
    if not isinstance(left_input, dict) or not isinstance(right_input, dict):
        return list(SCOPE_FIELDS)
    return [f for f in SCOPE_FIELDS
            if not left_input.get(f) or left_input.get(f) != right_input.get(f)]


def _typed_equal(a, b):
    """Compare structured checkpoint values without bool/int coercion."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_typed_equal(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_typed_equal(x, y) for x, y in zip(a, b))
    return a == b


def checkpoint_matches(a, b):
    """Checkpoint correspondence by identity of every field, never by predicate implication."""
    keys = ("observable", "domain", "edge", "phase", "type", "expected", "condition", "obligationId", "quantifier")
    if any(k not in a or k not in b for k in keys):
        return "unknown"
    return "match" if all(_typed_equal(a[k], b[k]) for k in keys) else "mismatch"


def compare_pattern_signatures(left, right, comparison, legal=None):
    """Finite signature comparison. Stimulus inclusion alone never proves pattern inclusion."""
    validation = validate_comparison_input(comparison)
    if validation["result"] != "ok":
        return {"classification": "unknown", "reason": "comparison input unresolved"}
    if (left.get("id"), right.get("id")) != (comparison["leftRef"], comparison["rightRef"]):
        return {"classification": "unknown", "reason": "pattern reference mismatch"}
    if any(scope_mismatch(comparison, p.get("scope", {})) for p in (left, right)):
        return {"classification": "unknown", "reason": "scope or semantics mismatch"}
    for field in ("resetAssumption", "transactionId", "resourceCoordinate", "terminationCondition"):
        if not left.get(field) or left.get(field) != right.get(field):
            return {"classification": "unknown", "reason": field + " differs or is unresolved"}
    relation = classify_stimulus(left.get("stimulusSet"), right.get("stimulusSet"), legal)
    if relation["result"] in UNJUDGED_STATUSES or relation["result"] in ("unknown", "empty"):
        return {"classification": "unknown", "reason": "stimulus relation unresolved", "stimulus": relation}
    a, b = left.get("expectedChecks"), right.get("expectedChecks")
    if not isinstance(a, list) or not isinstance(b, list) or not a or not b or not all(isinstance(c, dict) for c in a + b):
        return {"classification": "unknown", "reason": "checkpoints unresolved", "stimulus": relation}
    pairs, used_right = [], set()
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            if j not in used_right and checkpoint_matches(x, y) == 'match':
                pairs.append((i, j))
                used_right.add(j)
                break
    unmatched_a = [i for i in range(len(a)) if not any(i == x for x, _ in pairs)]
    unmatched_b = [i for i in range(len(b)) if not any(i == y for _, y in pairs)]
    checkpoint_review = [dict(left=i, right=j, result=checkpoint_matches(x, y),
                              differingFields=[k for k in ("observable", "domain", "edge", "phase", "type", "expected",
                                                           "condition", "obligationId", "quantifier")
                                               if k in x and k in y and x[k] != y[k]])
                         for i, x in enumerate(a) for j, y in enumerate(b)]
    stim = relation["result"]
    if any(r['result'] == 'unknown' for r in checkpoint_review):
        cls = 'unknown'
    elif stim == "disjoint":
        cls = "distinct"
    elif unmatched_a or unmatched_b:
        cls = "partial_overlap"
    elif stim == "equivalent_candidate":
        cls = "equivalence_candidate"
    elif left.get("executionGuaranteed") is True and right.get("executionGuaranteed") is True:
        cls = {"left_included_in_right_candidate": "left_included",
               "right_included_in_left_candidate": "right_included"}.get(stim, "partial_overlap")
    else:
        cls = "partial_overlap"
    return {"classification": cls, "stimulus": relation, "matchedCheckpointPairs": pairs,
            "unmatchedLeft": unmatched_a, "unmatchedRight": unmatched_b, "checkpointReview": checkpoint_review}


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
    if len(by_id) != len(patterns):
        raise ValueError("duplicate pattern id")
    for p in patterns:
        if type(p.get("cost")) is not int or p["cost"] <= 0:
            raise ValueError("cost must be a positive integer: %s" % p["id"])
    if len({p.get("costUnit") for p in patterns}) > 1:
        raise ValueError("costUnit differs or is unresolved; costs are not comparable")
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


def refuted_keys(refutations):
    """Obligation keys with at least one refutation witness (gap_refutation.refute results)."""
    return {r["obligationRef"] for r in (refutations or []) if r.get("witnesses")}


def unresolved_refutation_keys(refutations):
    return {r['obligationRef'] for r in (refutations or []) if r.get('obligationRef')
            and (r.get('solverStatus') not in ('sat', 'unsat') or r.get('queue')
                 or r.get('verdict') == 'scope_empty')}


def _cover_refs(pattern, key, fields=("sourceRefs", "evidenceRefs")):
    """Refs recorded on the cover entries of `key` (string entries carry none)."""
    refs = []
    for e in pattern.get("covers", []):
        if isinstance(e, dict) and e.get("key") == key:
            for f in fields:
                refs += [r for r in e.get(f, []) if r not in refs]
    return refs


def _declared_targets(pattern):
    """Keep even stale or unapproved source mappings visible during reduction."""
    return {e if isinstance(e, str) else e['key'] for e in pattern.get('covers', [])
            if (isinstance(e, str) and e) or (isinstance(e, dict) and isinstance(e.get('key'), str) and e['key'])}


def _checkpoint_conflict(source, survivor, key):
    """Do not replace a known checkpoint with a contradictory or incomplete one."""
    if 'stimulusSet' in source or 'stimulusSet' in survivor:
        left, right = _finite(source.get('stimulusSet')), _finite(survivor.get('stimulusSet'))
        if left is None or right is None or not left or not left <= right:
            return True
        if left != right and not (source.get('executionGuaranteed') is True and
                                  survivor.get('executionGuaranteed') is True):
            return True
    if 'expectedChecks' not in source and 'expectedChecks' not in survivor:
        return False  # legacy exact mappings do not carry a signature
    if 'expectedChecks' not in source or 'expectedChecks' not in survivor:
        return True
    if not all(isinstance(p['expectedChecks'], list) and all(isinstance(c, dict) for c in p['expectedChecks'])
               for p in (source, survivor)):
        return True
    left = [c for c in source['expectedChecks'] if c.get('obligationId') == key]
    right = [c for c in survivor['expectedChecks'] if c.get('obligationId') == key]
    return not left or not right or any(not any(checkpoint_matches(x, y) == 'match' for y in right) for x in left)


def build_merge_proposal(proposal_id, remove_ids, survivor_ids, patterns, scope_digest, refutations=None, review_refs=()):
    """MergeProposal candidate. approvable only when no removed target lacks a valid survivor cover
    and no involved obligation has a refutation witness."""
    by_id = {p["id"]: p for p in patterns}
    missing = [i for i in list(remove_ids) + list(survivor_ids) if i not in by_id]
    if missing:
        return dict(id=proposal_id, status="unknown", diagnostics=["unresolved pattern: " + i for i in missing])
    targets = sorted(set().union(*[_declared_targets(by_id[i]) for i in remove_ids])) if remove_ids else []
    diagnostics = []
    for f in COMBINE_GUARD_FIELDS:
        involved_ids = list(remove_ids) + list(survivor_ids)
        if any(f not in by_id[i] or by_id[i][f] is None for i in involved_ids):
            diagnostics.append("%s is missing; unresolved, no silent merge" % f)
        elif len({repr(by_id[i].get(f)) for i in involved_ids}) > 1:
            diagnostics.append("%s differs or is unresolved; no silent merge" % f)
    involved = list(remove_ids) + list(survivor_ids)
    units = {by_id[i].get("costUnit") for i in involved}
    if len(units) > 1:
        diagnostics.append("costUnit differs or is unresolved; costs are not mixed")
    involved_keys = set(targets)
    for s in survivor_ids:
        involved_keys |= valid_covers(by_id[s])
    refuted = sorted(involved_keys & refuted_keys(refutations))
    if refuted:
        diagnostics.append("refutation witness exists; not merged: " + ", ".join(refuted))
    unresolved = sorted(involved_keys & unresolved_refutation_keys(refutations))
    if unresolved:
        diagnostics.append('refutation unresolved; not merged: ' + ', '.join(unresolved))
    mappings, unmatched = [], []
    for key in targets:
        source_ids = [i for i in remove_ids if key in _declared_targets(by_id[i])]
        found = next((s for s in sorted(survivor_ids) if key in valid_covers(by_id[s])
                      and not any(_checkpoint_conflict(by_id[i], by_id[s], key) for i in source_ids)), None)
        source_valid = all(key in valid_covers(by_id[i]) for i in remove_ids if key in _declared_targets(by_id[i]))
        if found:
            survivor_refs = set(_cover_refs(by_id[found], key, ("sourceRefs",)))
            source_refs = {r for i in source_ids for r in _cover_refs(by_id[i], key, ("sourceRefs",))}
            if not survivor_refs or not source_refs:
                diagnostics.append("spec evidence missing for %s; unknown, not merged" % key)
                found = None
            elif survivor_refs != source_refs:
                diagnostics.append("evidence refs differ for %s; not merged" % key)
                found = None
        if found and source_valid and not diagnostics:
            refs = []
            for i in sorted(remove_ids):
                refs += [r for r in _cover_refs(by_id[i], key) if r not in refs]
            mappings.append(dict(target=key, survivor=found, sourcePatternRefs=sorted(
                i for i in remove_ids if key in valid_covers(by_id[i])), evidenceRefs=refs))
        else:
            unmatched.append(key)
    aliases = [dict(oldId=i, replacedBy=sorted(survivor_ids)) for i in sorted(remove_ids)]
    source_mappings = [dict(sourcePatternRef=i, target=key,
                            valid=key in valid_covers(by_id[i]), evidenceRefs=_cover_refs(by_id[i], key))
                       for i in sorted(remove_ids) for key in sorted(_declared_targets(by_id[i]))]
    survivor_mappings = [dict(survivorRef=s, target=key, evidenceRefs=_cover_refs(by_id[s], key))
                         for s in sorted(survivor_ids) for key in sorted(valid_covers(by_id[s]))]
    input_digests = {i: _digest(by_id[i]) for i in sorted(set(remove_ids) | set(survivor_ids))}

    def cost(ids):
        return sum(by_id[i].get("cost", 0) for i in ids)

    return dict(id=proposal_id, status="ok", sourcePatternRefs=sorted(remove_ids),
                survivorRefs=sorted(survivor_ids), scopeDigest=scope_digest,
                obligationMappings=mappings, sourceMappings=source_mappings, unmatchedTargets=unmatched, refutedTargets=refuted,
                survivorMappings=survivor_mappings,
                aliases=aliases, inputDigests=input_digests, reviewRefs=sorted(review_refs),
                estimatedCostBefore=None if len(units) > 1 else cost(involved),
                estimatedCostAfter=None if len(units) > 1 else cost(survivor_ids),
                costUnit=units.pop() if len(units) == 1 else None, diagnostics=diagnostics,
                approvable=not unmatched and not diagnostics,
                planValidity="plan_only", executedEvidenceValidity="not_carried_over",
                note="plan only; executed evidence of removed patterns is not carried over")


def reduction_diff(universe, before_ids, after_ids, patterns, mandatory=(), before_mutation=None, after_mutation=None):
    """Before/after display data (docs 5): unsatisfied obligations, mandatory patterns, detection difference."""
    by_id = {p["id"]: p for p in patterns}

    def unsatisfied(ids):
        covered = set()
        for i in ids:
            if i in by_id:
                covered |= valid_covers(by_id[i])
        return sorted(set(universe) - covered)

    before, after = unsatisfied(before_ids), unsatisfied(after_ids)
    out = dict(unsatisfiedBefore=before, unsatisfiedAfter=after,
               newlyUnsatisfied=sorted(set(after) - set(before)),
               removedPatterns=sorted(set(before_ids) - set(after_ids)),
               mandatory=list(mandatory),
               mandatoryRemoved=sorted(set(mandatory) - set(after_ids)),
               detectionRegressions=None)
    if before_mutation is not None and after_mutation is not None:
        out["detectionRegressions"] = detection_regressions(before_mutation, after_mutation)
    return out


def detection_regressions(before, after):
    """Mutation ids killed before reduction that are not killed after (blocks approval)."""
    return sorted(m for m, s in before.items() if s == "killed" and after.get(m) != "killed")


MUTATION_STATUSES = ("killed", "survived", "equivalent_candidate", "invalid", "timeout", "not_run")
MUTATION_STATES = MUTATION_STATUSES
MUTATION_KINDS = ("rtl", "spec")


class MutationResult(str):
    """Mutation state that compares equal to its state string and also exposes dict-style access."""

    def __new__(cls, state, **details):
        obj = super().__new__(cls, state)
        obj.details = dict(details, state=state)
        return obj

    def __getitem__(self, key):
        if isinstance(key, str):
            return self.details[key]
        return str.__getitem__(self, key)

    def get(self, key, default=None):
        return self.details.get(key, default)


def _run_status(run):
    if run is None:
        return None
    return run.get("status", run.get("result"))


def classify_mutation(case, baseline, mutant, compiled=True, equivalent_reviewed=False):
    """Mutation state (docs 6). baseline/mutant: dict(status|result=PASS|FAIL|compile_error|timeout|not_run, failedCheckers=[...]) or None.

    killed only if the baseline PASSes and an intended checker FAILs on a compiled mutant.
    Returns a MutationResult (a str equal to the state, with ["state"], ["id"], ["reason"] access).
    """
    cid = case.get("id")

    def res(state, reason=None):
        extra = dict(id=cid)
        if reason:
            extra["reason"] = reason
        return MutationResult(state, **extra)

    if case.get("mutationKind") not in MUTATION_KINDS:
        return res("invalid", "mutation case or kind unresolved")
    if ("baselineDigest" in case or "mutatedArtifactDigest" in case) and not (
            case.get("baselineDigest") and case.get("mutatedArtifactDigest")):
        return res("invalid", "artifact digest unresolved")
    b, m = _run_status(baseline), _run_status(mutant)
    if b in ("FAIL", "compile_error"):
        return res("invalid", "baseline control did not PASS; experiment void")
    if "timeout" in (b, m):
        return res("timeout")
    if b in (None, "not_run") or m in (None, "not_run"):
        return res("not_run")
    if b != "PASS":
        return res("invalid", "baseline control did not PASS; experiment void")
    if not compiled or m == "compile_error":
        return res("invalid", "compile failure is never killed")
    if m == "PASS":
        reviewed = equivalent_reviewed or case.get("equivalentCandidate")
        return res("equivalent_candidate" if reviewed else "survived")
    if m != "FAIL":
        return res("invalid", "unknown mutant status")
    intended = set(case.get("expectedDetectionRefs") or [])
    failed = set(mutant.get("failedCheckers") or [])
    if intended and intended & failed:
        return res("killed")
    return res("survived", "failed, but not by an intended checker" if intended else "no expectedDetectionRefs")


def mutation_score(results, approved_equivalent=()):
    """score = killed / approved valid non-equivalent mutants; null when the denominator is 0.

    results: {id: state} or [{id, state}]. Unresolved mutants are listed and block completion.
    """
    if isinstance(results, dict):
        items = sorted(results.items())
    else:
        items = [(r["id"], r["state"]) for r in results]
    if any(not isinstance(mid, str) or not mid for mid, _ in items):
        raise ValueError("mutation ids must be non-empty strings")
    if len({mid for mid, _ in items}) != len(items):
        raise ValueError("duplicate mutation id")
    approved = set(approved_equivalent)
    counts = {s: 0 for s in MUTATION_STATES}
    denominator = killed = 0
    unresolved = []
    for mid, state in items:
        counts[state] = counts.get(state, 0) + 1
        if state == "invalid" or (mid in approved and state == "equivalent_candidate"):
            continue
        if state in ("killed", "survived"):
            denominator += 1
            killed += state == "killed"
        else:
            unresolved.append(mid)
    return dict(score=killed / denominator if denominator else None, killed=killed, denominator=denominator,
                counts=counts, unresolved=unresolved, unjudged=len(unresolved),
                complete=not unresolved and denominator > 0,
                note="finite mutation set; not proof of complete detection capability")


def quality_metrics(universe, patterns=None, mutation=None, *, quality_counts=None):
    """Separate indicators (docs 7), no aggregate score. Not-run or unknown values are None.

    Given a dict of precomputed values, passes them through; given (universe, patterns[, mutation]), computes them.
    """
    if isinstance(universe, dict) and patterns is None:
        names = ("obligationMappingRate", "evidenceResolutionRate", "conditionSplitRate", "observationMappingRate",
                 "falseAlarmRate", "mutationScore", "unprocessedCount", "executionCost")
        out = {n: universe.get(n) for n in names}
        out["combinedScore"] = None
        return out
    universe = set(universe)
    patterns = list(patterns or [])
    covered = set()
    for p in patterns:
        covered |= valid_covers(p) & universe
    units = {p.get("costUnit") for p in patterns}
    cost = None
    if (len(units) == 1 and all(isinstance(u, str) and u for u in units)
            and all(type(p.get("cost")) in (int, float) and p["cost"] > 0
                    and p["cost"] < float("inf") for p in patterns)):
        cost = dict(total=sum(p["cost"] for p in patterns), unit=units.pop())
    obligation_rate = len(covered) / len(universe) if universe else None
    rates = quality_rates(quality_counts)
    return dict(obligationCoverage=obligation_rate, obligationMappingRate=obligation_rate,
                evidenceResolutionRate=rates["evidenceResolutionRate"],
                conditionSplitRate=rates["conditionSplitRate"],
                observationMappingRate=rates["observationMappingRate"], falseAlarmRate=rates["falseAlarmRate"],
                unprocessedCount=len(universe - covered),
                unhandledCount=len(universe - covered), unhandled=sorted(universe - covered),
                mutationScore=mutation_score(mutation)["score"] if mutation is not None else None,
                executionCost=cost, combinedScore=None)


QUALITY_RATE_NAMES = ("obligationMapping", "evidenceResolution", "conditionSplit", "observationMapping", "falseAlarm")


def quality_rates(counts):
    """Separate rates (docs 7) from caller-supplied {name: (numerator, denominator)}.

    Missing, not-run (None) or zero-denominator entries are None; no aggregate is produced.
    """
    out = {}
    for name in QUALITY_RATE_NAMES:
        pair = (counts or {}).get(name)
        ok = (isinstance(pair, (tuple, list)) and len(pair) == 2
              and all(isinstance(v, int) and not isinstance(v, bool) for v in pair)
              and pair[1] > 0 and 0 <= pair[0] <= pair[1])
        out[name + "Rate"] = pair[0] / pair[1] if ok else None
    out["combinedScore"] = None
    return out


def apply_merge_proposal(first, second, *rest, refutations=None):
    """Approval-time CAS (docs 4). Two call forms share this name:

    (state, proposal, patterns, expected_version, expected_scope_digest) -> dict(applied, state | reason)
    (proposal, store[, refutations]) -> (dict(applied, aliases, reasons), new_store)
    """
    if len(rest) >= 3:
        return _apply_to_state(first, second, *rest[:3], refutations=refutations)
    if rest:
        refutations = rest[0]
    return _apply_to_store(first, second, refutations)


def _apply_to_state(state, proposal, patterns, expected_version, expected_scope_digest, refutations=None):
    """state={version, patterns:[id], aliases:{old: survivor}}.

    Re-checks version, scopeDigest and mapping table against the current patterns; on any
    failure the original state is returned unchanged (rollback). Old evidence is not moved.
    """
    def fail(reason):
        return dict(applied=False, reason=reason, state=state)

    if state.get("version") != expected_version:
        return fail("version conflict")
    if proposal.get("scopeDigest") != expected_scope_digest:
        return fail("scopeDigest mismatch")
    fresh = build_merge_proposal(proposal.get("id"), proposal.get("sourcePatternRefs", []),
                                 proposal.get("survivorRefs", []), patterns, expected_scope_digest, refutations)
    if fresh.get("status") != "ok" or not fresh.get("approvable"):
        return fail("proposal no longer approvable")
    if fresh["obligationMappings"] != proposal.get("obligationMappings"):
        return fail("mapping table changed")
    missing = [i for i in fresh["sourcePatternRefs"] + fresh["survivorRefs"] if i not in state.get("patterns", [])]
    if missing:
        return fail("pattern not in state: " + ",".join(missing))
    new = dict(version=expected_version + 1,
               patterns=[i for i in state["patterns"] if i not in fresh["sourcePatternRefs"]],
               aliases=dict(state.get("aliases", {})))
    for old in fresh["sourcePatternRefs"]:
        new["aliases"][old] = fresh["survivorRefs"][0] if len(fresh["survivorRefs"]) == 1 else sorted(fresh["survivorRefs"])
    return dict(applied=True, state=new)


def _apply_to_store(proposal, store, refutations=None):
    """store: {id: pattern}. Rechecks approvable, input digests, mapping validity and refutations on a copy;
    any failure leaves the original store untouched (rollback). Old ids are kept as aliases.
    """
    work = dict(store)
    reasons = []
    if proposal.get("status") != "ok" or not proposal.get("approvable"):
        reasons.append("proposal not approvable")
    for pid, digest in sorted(proposal.get("inputDigests", {}).items()):
        if pid not in work:
            reasons.append("pattern missing: " + pid)
        elif _digest(work[pid]) != digest:
            reasons.append("digest changed: " + pid)
    if not reasons:
        for m in proposal.get("obligationMappings", []):
            if m["target"] not in valid_covers(work[m["survivor"]]):
                reasons.append("mapping no longer valid: " + m["target"])
        stale = sorted(set(proposal.get("refutedTargets", [])) | (
            {m["target"] for m in proposal.get("obligationMappings", [])} & refuted_keys(refutations)))
        reasons += ["refutation witness exists: " + k for k in stale]
        targets = {m['target'] for m in proposal.get('obligationMappings', [])}
        reasons += ['refutation unresolved: ' + k for k in sorted(targets & unresolved_refutation_keys(refutations))]
    if reasons:
        return dict(applied=False, reasons=sorted(set(reasons))), store
    for pid in proposal["sourcePatternRefs"]:
        del work[pid]
    return dict(applied=True, aliases=proposal["aliases"], reasons=[]), work


def reduction_gate(proposal, before, after, refutations=None):
    """Approval gate: no unmatched targets, no refuted obligation, no detection regression (docs 4, 6)."""
    reasons = []
    if proposal.get("status") != "ok" or not proposal.get("approvable"):
        reasons.append("proposal not approvable")
    if not before or not after or set(before) != set(after):
        reasons.append("mutation evidence missing or scope differs")
    if any(s not in ("killed", "survived") for s in list((before or {}).values()) + list((after or {}).values())):
        reasons.append("mutation evidence unresolved")
    hit = {m["target"] for m in proposal.get("obligationMappings", [])} | set(proposal.get("unmatchedTargets", []))
    reasons += ["refutation witness: " + k for k in sorted(hit & refuted_keys(refutations))]
    reasons += ["refutation unresolved: " + k for k in sorted(hit & unresolved_refutation_keys(refutations))]
    reasons += ["detection regression: " + m for m in detection_regressions(before or {}, after or {})]
    return dict(approvable=not reasons, reasons=sorted(set(reasons)))
