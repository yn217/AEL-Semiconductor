"""EXT-131 counterexample minimization over a synthetic replay (not real RTL replay)."""
RESOLVED = ('not_reproduced', 'different_failure', 'invalid')
MAX_GLOBAL_TOKENS = 16


def replay(case, stimulus):
    if case['kind'] == 'table':
        return case['outcomes'].get(stimulus, 'not_reproduced')
    occ = case['seed']
    for token in stimulus:
        if token not in 'WRIB':
            return 'invalid'
        wr, rd = token in 'WB', token in 'RB'
        expected = wr and occ < 8
        mutant = wr and (occ < 8 or rd)
        if expected != mutant:
            return 'reproduced'
        occ += int(mutant) - int(rd and occ > 0)
    return 'not_reproduced'


def reduce_case(case):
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
