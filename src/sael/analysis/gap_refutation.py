"""EXT-126 candidate: deterministic generation-gap refutation (docs/verification-gap-refutation-contract.md).

Computes E and C minus the union of approved checkpoint regions H. Results are
refutation candidates only; they never prove completeness or approve anything.
"""
from itertools import product
from math import prod

ENGINE_VERSION = "gap-refutation-0.1"


def _key(assignment, variables):
    # Python otherwise treats True and 1 as the same assignment.
    return tuple((type(assignment[v]).__name__, assignment[v]) for v in variables)


def refute(obligation, checkpoints, *, bound=10000):
    """Evaluate each independently required checkpoint, including when several share a condition.

    A multi-checkpoint mapping must explicitly name its requiredCheckpointRef.
    Legacy single-checkpoint input remains scoped by the enclosing obligation.
    """
    required = obligation.get("requiredCheckpoints")
    if required is None:
        return _refute_one(obligation, checkpoints, bound=bound)
    if not isinstance(required, list) or not required or any(
            not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"] for r in required):
        raise ValueError("requiredCheckpoints must contain identified checkpoints")
    if len({r["id"] for r in required}) != len(required):
        raise ValueError("duplicate required checkpoint id")
    if type(bound) is not int or bound < 0:
        raise ValueError("nonnegative integer bound required")
    size = prod(len(v) for v in obligation["variables"].values()) * len(required)
    if size > bound:
        return dict(obligationRef=obligation["id"], engineVersion=ENGINE_VERSION, solverStatus="unknown", verdict="unknown",
                    witnesses=[], queue=[], limitations=["global_bound_exceeded"],
                    scope=dict(bound=bound, requiredEvaluations=size),
                    unprocessedCheckpointRefs=[r["id"] for r in required])
    if any(not all(isinstance(r.get(k), str) and r[k] for k in
                   ("observable", "phase", "checkerRef", "expectedRef")) for r in required):
        return dict(obligationRef=obligation["id"], engineVersion=ENGINE_VERSION, solverStatus="unknown", verdict="unknown",
                    witnesses=[], queue=[], limitations=["incomplete_required_checkpoint_semantics"], scope=dict(bound=bound))
    checkpoints = list(checkpoints)
    results = []
    for requirement in required:
        mappings = [cp for cp in checkpoints if cp.get("requiredCheckpointRef") == requirement["id"]
                    and cp.get("obligationRef") == obligation["id"]]
        scoped = dict(obligation, requiredCheckpoint={k: v for k, v in requirement.items() if k != "id"})
        if "expectations" in requirement:
            scoped["expectations"] = requirement["expectations"]
            scoped["requiredCheckpoint"].pop("expectations", None)
        result = _refute_one(scoped, mappings, bound=bound)
        for item in result["witnesses"] + result["queue"]:
            item["probeRef"] = f'{obligation["id"]}:{requirement["id"]}:' + item["probeRef"].split(":", 1)[-1]
            item["requiredCheckpointRef"] = requirement["id"]
            if "missingCheckpointRefs" in item:
                item["missingCheckpointRefs"] = [requirement["id"]]
        results.append(dict(requiredCheckpointRef=requirement["id"], **result))
    statuses = {r["solverStatus"] for r in results}
    status = "sat" if "sat" in statuses else "unknown" if "unknown" in statuses else "unsat"
    verdicts = {r["verdict"] for r in results}
    verdict = ("candidates" if "candidates" in verdicts else "unknown" if "unknown" in verdicts
               else "scope_empty" if verdicts == {"scope_empty"} else "no_candidate_in_scope")
    return dict(obligationRef=obligation["id"], engineVersion=ENGINE_VERSION, solverStatus=status, verdict=verdict,
                witnesses=[w for r in results for w in r["witnesses"]], queue=[q for r in results for q in r["queue"]],
                checkpointReview=[dict(requiredCheckpointRef=r["requiredCheckpointRef"], **review)
                                  for r in results for review in r.get("checkpointReview", [])],
                checkpointResults=results, sourceRefs=obligation.get("sourceRefs", []), scope=dict(bound=bound),
                generator="deterministic_enumeration", judgment="candidate_unapproved",
                limitations=["scoped_only", "not_a_completeness_proof"])


def _refute_one(obligation, checkpoints, *, bound):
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
    domains = obligation["variables"]
    if any(not isinstance(domains[v], (list, tuple)) or any(type(x) not in (str, int, bool) for x in domains[v])
           for v in variables):
        return dict(obligationRef=obligation["id"], solverStatus="unknown", verdict="unknown",
                    witnesses=[], queue=[], limitations=["unsupported_variable_domain"], scope=dict(bound=bound))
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
    names = {}
    for assignment in legal:
        key = _key(assignment, variables)
        name = "|".join(str(assignment[v]) for v in variables)
        if name in names and names[name] != key:
            return dict(obligationRef=obligation["id"], solverStatus="unknown", verdict="unknown",
                        witnesses=[], queue=[], limitations=["ambiguous_assignment_key"],
                        scope=dict(bound=bound, size=len(legal)))
        names[name] = key
    required = obligation["requiredCheckpoint"]
    if not isinstance(required, dict) or not all(isinstance(required.get(k), str) and required[k]
            for k in ("observable", "phase", "checkerRef", "expectedRef")) or not obligation.get("scopeDigest"):
        return dict(obligationRef=obligation["id"], solverStatus="unknown", verdict="unknown",
                    witnesses=[], queue=[], limitations=["incomplete_checkpoint_or_scope"], scope=dict(bound=bound))
    covered, unapproved = set(), set()
    checkpoint_review = []
    for cp in checkpoints:
        mismatches = sorted(k for k, v in required.items() if cp.get(k) != v)
        if cp.get("obligationRef") != obligation["id"]:
            mismatches.append("obligationRef")
        if cp.get("scopeDigest") != obligation["scopeDigest"]:
            mismatches.append("scopeDigest")
        assignments = cp.get("assignments")
        if not isinstance(assignments, (list, tuple)) or any(
                not isinstance(a, dict) or any(v not in a or type(a[v]) not in (str, int, bool) for v in variables)
                for a in assignments):
            mismatches.append("assignments")
        checkpoint_review.append(dict(checkpointRef=cp["id"], status=cp.get("status", "unknown"),
                                      mismatchedFields=mismatches,
                                      includedInCoverage=not mismatches and cp.get("status") == "approved"))
        if not mismatches:
            target = covered if cp.get("status") == "approved" else unapproved
            target.update(_key(a, variables) for a in cp["assignments"])
    witnesses, queue = [], []
    for a in legal:
        key = _key(a, variables)
        if key in covered:
            continue
        name = "|".join(str(a[v]) for v in variables)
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
