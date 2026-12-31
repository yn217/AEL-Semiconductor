"""EXT-131 bounded trace reduction with a caller-supplied replay adapter.

The adapter must validate the pinned initialization, stimulus and checker.
No source, original trace, or external runner is modified by this module.
"""
from hashlib import sha256
from itertools import combinations
import json

from sael.analysis.counterexample_minimization import compare_failure

_RESOLVED = {'not_reproduced', 'different_failure', 'invalid'}
_GATES = ('environmentValid', 'stimulusValid', 'observationsComplete', 'checkerValid', 'terminated')


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def replay_input_digest(candidate, binding):
    """Identity the replay adapter must return for the exact ordered input."""
    return _digest([binding, list(candidate)])


def reduce_trace(steps, *, scope, signatures, root_cause_refs, replay, dependencies=None,
                 budget=100, repetitions=1, global_search=False):
    """Reduce ordered step IDs while preserving all target signatures and roots.

    replay(tuple_of_ids, scope_digest) returns a result with scopeDigest, initializationRef,
    candidateDigest, status, gate booleans, signatures, rootCauseRefs,
    rootCauseEvidenceRef and rootCauseVerified.
    The budget counts candidate adapter calls, excluding baseline/final replay.
    Global search covers only dependency-closed subsequences of the input.
    """
    if (not isinstance(steps, (list, tuple)) or len(steps) > 256 or
            any(not isinstance(s, str) or not s for s in steps) or len(set(steps)) != len(steps)):
        raise ValueError('Unique ordered step IDs required')
    if (not isinstance(scope, dict) or any(not isinstance(scope.get(k), str) or not scope[k] for k in
            ('snapshotId', 'profileId', 'originalTraceRef', 'initializationRef', 'manifestDigest'))):
        raise ValueError('Pinned trace scope and initialization required')
    if (not isinstance(signatures, list) or not signatures or any(not isinstance(s, dict) for s in signatures)
            or len({_digest(s) for s in signatures}) != len(signatures)):
        raise ValueError('Distinct target signatures required')
    policy = scope.get('comparisonPolicy', 'absolute')
    if policy not in ('absolute', 'transaction_relative'):
        raise ValueError('Unsupported signature comparison')
    if any(compare_failure(s, s, policy) != 'reproduced' for s in signatures):
        raise ValueError('Incomplete target signature')
    if (not isinstance(root_cause_refs, (list, tuple)) or not root_cause_refs or
            any(not isinstance(r, str) or not r for r in root_cause_refs)):
        raise ValueError('Root cause references required')
    if (type(budget) is not int or budget < 0 or type(repetitions) is not int or
            not 1 <= repetitions <= 5 or type(global_search) is not bool):
        raise ValueError('Invalid replay limits')
    original = tuple(steps)
    deps = dependencies or {}
    if not isinstance(deps, dict) or any(k not in original or not isinstance(v, (list, tuple, set)) or
            any(p not in original for p in v) for k, v in deps.items()):
        raise ValueError('Invalid step dependencies')
    parents = {s: set(deps.get(s, ())) for s in original}
    positions = {s: i for i, s in enumerate(original)}
    if any(positions[p] >= positions[s] for s, ps in parents.items() for p in ps):
        raise ValueError('Dependencies must precede their dependent steps')
    binding = _digest([scope, original, signatures, sorted(set(root_cause_refs)),
                       {k: sorted(v) for k, v in parents.items()}, repetitions])
    wanted_roots = set(root_cause_refs)
    attempts, total_calls, history, cache = 0, 0, [], {}

    def run(candidate):
        nonlocal total_calls
        total_calls += 1
        try:
            result = replay(candidate, binding)
        except TimeoutError:
            return 'timeout'
        except Exception:
            return 'error'
        if not isinstance(result, dict):
            return 'unknown'
        status = result.get('status', 'unknown')
        if (result.get('scopeDigest') != binding or result.get('initializationRef') != scope['initializationRef']
                or result.get('candidateDigest') != replay_input_digest(candidate, binding)):
            return 'unknown'
        if status == 'invalid':
            return 'invalid' if result.get('invalidVerified') is True else 'unknown'
        if status in ('timeout', 'error', 'flaky', 'unknown'):
            return status
        if any(result.get(g) is not True for g in _GATES):
            return 'unknown'
        if status == 'not_reproduced':
            return status
        if status not in ('reproduced', 'different_failure'):
            return 'unknown'
        actual = result.get('signatures')
        if not isinstance(actual, list):
            return 'unknown'
        # Match each target to a distinct observed signature.
        used = set()
        for target in signatures:
            comparisons = [(i, compare_failure(a, target, policy))
                           for i, a in enumerate(actual) if i not in used]
            matches = [i for i, outcome in comparisons if outcome == 'reproduced']
            if not matches:
                return 'unknown' if any(outcome == 'unknown' for _, outcome in comparisons) else 'different_failure'
            used.add(matches[0])
        if (result.get('rootCauseVerified') is not True or not result.get('rootCauseEvidenceRef') or
                not isinstance(result.get('rootCauseRefs'), list) or
                any(not isinstance(r, str) for r in result['rootCauseRefs']) or
                not wanted_roots <= set(result['rootCauseRefs'])):
            return 'unknown'
        return 'reproduced' if status == 'reproduced' else 'unknown'

    def repeated(candidate):
        outcomes = [run(candidate) for _ in range(repetitions)]
        return outcomes[0] if len(set(outcomes)) == 1 else 'flaky'

    baseline = repeated(original)
    if baseline != 'reproduced':
        return dict(scopeDigest=binding, minimum=baseline, best=None, attempts=0, totalReplayCalls=total_calls, history=[],
                    baselineReplay=baseline, finalReplay=None)
    cache[original] = baseline

    def query(candidate):
        nonlocal attempts
        if candidate in cache:
            return cache[candidate]
        if attempts + repetitions > budget:
            return 'budget'
        attempts += repetitions
        outcome = repeated(candidate)
        cache[candidate] = outcome
        history.append(dict(steps=list(candidate), inputDigest=replay_input_digest(candidate, binding), outcome=outcome))
        return outcome

    def remove(candidate, removed):
        removed = set(removed)
        while True:
            expanded = removed | {s for s in candidate if parents[s] & removed}
            if expanded == removed:
                return tuple(s for s in candidate if s not in removed)
            removed = expanded

    best = original
    # Coarse-to-fine complement trials, followed by a complete single-step pass.
    granularity = 2
    while len(best) >= 2:
        size = (len(best) + granularity - 1) // granularity
        improved = False
        for start in range(0, len(best), size):
            trial = remove(best, best[start:start + size])
            outcome = query(trial) if len(trial) < len(best) else 'invalid'
            if outcome == 'budget':
                break
            if outcome == 'reproduced':
                best, granularity, improved = trial, 2, True
                break
        if improved:
            continue
        if granularity >= len(best):
            break
        granularity = min(len(best), granularity * 2)
    while True:
        clean, improved = True, False
        for step in best:
            trial = remove(best, [step])
            outcome = query(trial)
            if outcome == 'reproduced':
                best, improved = trial, True
                break
            clean = clean and outcome in _RESOLVED
        if not improved:
            break
    minimum = 'local_minimal' if clean else 'best_found'
    if global_search and len(original) <= 16:
        local_best = best
        complete = True
        exhausted = False
        for n in range(len(best)):
            for candidate in combinations(original, n):
                chosen = set(candidate)
                if any(not parents[s] <= chosen for s in candidate):
                    continue
                outcome = query(candidate)
                if outcome == 'budget':
                    complete = False
                    exhausted = True
                    break
                if outcome == 'reproduced':
                    best = candidate
                    break
                if outcome not in _RESOLVED:
                    complete = False
            if exhausted or len(best) == n:
                break
        if complete:
            minimum = 'global_minimum_scoped'
        elif minimum != 'local_minimal' or best != local_best:
            minimum = 'best_found'
    final = repeated(best)
    if final != 'reproduced':
        minimum = 'unconfirmed'
    return dict(scopeDigest=binding, minimum=minimum, best=list(best), attempts=attempts, totalReplayCalls=total_calls,
        finalInputDigest=replay_input_digest(best, binding),
        history=history, baselineReplay=baseline, finalReplay=final,
        originalEventMapping=[original.index(s) for s in best],
        rootCauseRefs=sorted(wanted_roots), optimalityScope='dependency_closed_input_subsequences')
