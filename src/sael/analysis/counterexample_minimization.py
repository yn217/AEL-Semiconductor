"""EXT-131 counterexample minimization over a synthetic replay (not real RTL replay)."""
RESOLVED = ('not_reproduced', 'different_failure', 'invalid')
MAX_GLOBAL_TOKENS = 16


def compare_failure(actual, target, policy='absolute'):
    """Compare violation identity; a matching signature alone does not prove root cause."""
    fields = ('obligationRef', 'checkpointRef', 'checkerRef', 'instanceRef',
              'observableRef', 'violationKind', 'phase')
    if policy not in ('absolute', 'transaction_relative'):
        return 'unknown'
    fields += ('cycle',) if policy == 'absolute' else ('transactionRef', 'relativeCycle')
    if isinstance(target, dict) and 'rootCauseRef' in target:
        fields += ('rootCauseRef',)
    if not isinstance(actual, dict) or not isinstance(target, dict) or any(
            actual.get(k) is None or target.get(k) is None for k in fields):
        return 'unknown'
    return 'reproduced' if all(actual[k] == target[k] for k in fields) else 'different_failure'


def replay(case, stimulus):
    if case['kind'] == 'table':
        outcome = case['outcomes'].get(stimulus, 'not_reproduced')
        if isinstance(outcome, dict):
            status = outcome.get('status', 'unknown')
            if status == 'reproduced' and 'targetFailure' in case:
                return compare_failure(outcome.get('signature'), case['targetFailure'],
                                       case.get('comparisonPolicy', 'absolute'))
            return status
        if outcome == 'reproduced' and 'targetFailure' in case:
            return 'unknown'
        return outcome
    occ = case['seed']
    for token in stimulus:
        if token not in 'WRIB':
            return 'invalid'
        wr, rd = token in 'WB', token in 'RB'
        expected = wr and occ < 8
        mutant = wr and (occ < 8 or rd)
        if expected != mutant:
            return 'unknown' if 'targetFailure' in case else 'reproduced'
        occ += int(mutant) - int(rd and occ > 0)
    return 'not_reproduced'


def reduce_case(case):
    if not isinstance(case, dict) or case.get('kind') not in ('table', 'fifo'):
        raise ValueError('Unsupported replay kind')
    if not isinstance(case.get('input'), str):
        raise ValueError('Replay input must be a string')
    if type(case.get('budget')) is not int or case['budget'] < 0:
        raise ValueError('Replay budget must be a nonnegative integer')
    baseline = replay(case, case['input'])
    if baseline != 'reproduced':
        return dict(minimum=baseline, best=None, attempts=0)
    best, attempts = case['input'], 0
    cache = {best: baseline}

    def query(s):
        nonlocal attempts
        if s in cache:
            return cache[s]
        if attempts >= case['budget']:
            return 'budget'
        attempts += 1
        cache[s] = replay(case, s)
        return cache[s]

    while True:
        clean, improved = True, False
        for i in range(len(best)):
            s = best[:i] + best[i + 1:]
            r = query(s)
            if r == 'reproduced':
                best, improved = s, True
                break
            if r not in RESOLVED:
                clean = False
        if not improved:
            break
    minimum = 'local_minimal' if clean else 'best_found'
    if case.get('global') is not False and len(case['input']) <= MAX_GLOBAL_TOKENS:
        universe = {''}
        for ch in case['input']:
            universe |= {s + ch for s in universe}
        complete = True
        for s in sorted(universe, key=lambda x: (len(x), x)):
            if len(s) >= len(best):
                break
            r = query(s)
            if r == 'reproduced':
                best = s
                break
            if r not in RESOLVED:
                complete = False
        if complete:
            minimum = 'global_minimum_scoped'
        elif not (minimum == 'local_minimal' and best == case['input']):
            minimum = 'best_found'
    return dict(minimum=minimum, best=best, attempts=attempts, finalReplay=replay(case, best))
