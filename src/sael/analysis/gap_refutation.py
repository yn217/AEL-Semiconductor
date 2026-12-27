"""EXT-126 candidate: deterministic generation-gap refutation (docs/verification-gap-refutation-contract.md).

Computes E and C minus the union of approved checkpoint regions H. Results are
refutation candidates only; they never prove completeness or approve anything.
"""
from itertools import product
from math import prod

ENGINE_VERSION = "gap-refutation-0.1"


def _key(assignment, variables):
    return tuple(assignment[v] for v in variables)


def refute(obligation, checkpoints, *, bound=10000):
    """obligation: id, variables{name:[values]}, excluded[assignments], expectations{"a|b": expected|None},
    requiredCheckpoint{observable, phase}, sourceRefs. checkpoint: id, status, observable, phase, assignments."""
    variables = sorted(obligation["variables"])
    if type(bound) is not int or bound < 0:
        raise ValueError("nonnegative integer bound required")
    refs = obligation.get("sourceRefs")
    if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or not r for r in refs):
        return dict(obligationRef=obligation["id"], solverStatus="unknown", verdict="unknown",
                    witnesses=[], queue=[], limitations=["missing_independent_source"],
                    scope=dict(bound=bound))
    size = prod(len(obligation["variables"][v]) for v in variables)
    if size > bound:
        return dict(obligationRef=obligation["id"], solverStatus="unknown", verdict="unknown",
                    witnesses=[], queue=[], limitations=["bound_exceeded"], scope=dict(bound=bound, size=size))
    space = (dict(zip(variables, vals)) for vals in product(*(obligation["variables"][v] for v in variables)))
    excluded = {_key(a, variables) for a in obligation.get("excluded", [])}
    legal = [a for a in space if _key(a, variables) not in excluded]
    if not legal:
        return dict(obligationRef=obligation["id"], solverStatus="unsat", verdict="scope_empty",
                    witnesses=[], queue=[], limitations=["E_and_C_empty_is_not_coverage"],
                    scope=dict(bound=bound, size=0))
    required = obligation["requiredCheckpoint"]
    covered, unapproved = set(), set()
    checkpoint_review = []
    for cp in checkpoints:
        mismatches = sorted(k for k, v in required.items() if cp.get(k) != v)
        checkpoint_review.append(dict(checkpointRef=cp["id"], status=cp["status"],
                                      mismatchedFields=mismatches,
                                      includedInCoverage=not mismatches and cp["status"] == "approved"))
        if not mismatches:
            target = covered if cp["status"] == "approved" else unapproved
            target.update(_key(a, variables) for a in cp["assignments"])
    witnesses, queue = [], []
    for a in legal:
        key = _key(a, variables)
        if key in covered:
            continue
        name = "|".join(str(k) for k in key)
        base = dict(probeRef=f"{obligation['id']}:{name}", assignment=a,
                    sourceRefs=obligation["sourceRefs"], scopeDigest=obligation.get("scopeDigest"))
        expected = obligation.get("expectations", {}).get(name)
        if expected is None:
            queue.append(dict(base, queue="expectation_tbd", kind="spec_gap"))
        else:
            witnesses.append(dict(base, solverStatus="sat", reachabilityStatus="not_run",
                                  expected=expected, kind="verification_gap",
                                  missingCheckpointRefs=[required["observable"]],
                                  mappingUnresolved=key in unapproved,
                                  limitations=["candidate_only", "reachability_not_checked"]))
    return dict(obligationRef=obligation["id"], engineVersion=ENGINE_VERSION,
                solverStatus="sat" if witnesses or queue else "unsat",
                verdict="candidates" if witnesses or queue else "no_candidate_in_scope",
                    witnesses=witnesses, queue=queue, checkpointReview=checkpoint_review,
                    sourceRefs=obligation["sourceRefs"], scope=dict(bound=bound, size=len(legal)),
                generator="deterministic_enumeration", judgment="candidate_unapproved",
                limitations=["scoped_only", "not_a_completeness_proof"])
