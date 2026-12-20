"""Bounded finite-domain solver over expr_eval (L04 / REM-034, docs/91 §8.1-8.3).

Not SAT/SMT: it enumerates the declared finite domains. Consequently
  sat      - a witness was found and re-evaluated,
  unsat    - the whole declared domain was enumerated, every evaluation was decided; scope is
             always "bounded" and never an unbounded proof,
  unknown  - some evaluation was unknown/unsupported/error (4-state, unobserved, unsupported syntax),
  timeout  - the enumeration budget ran out; never reported or cached as unsat.
Only approved assumptions are used. Nothing here is verified evidence or a requirement exclusion.
"""
from hashlib import sha256
from itertools import product
import json
import time

from expr_eval import evaluate_condition

SOLVER_VERSION = 'enum-1'
KINDS = ('satisfiability', 'overlap', 'gap', 'inclusion', 'equivalence')


def _size(variable):
    """Validate a domain and return its size without materializing any value."""
    kind = variable.get('type')
    if kind == 'Bool':
        return 2
    if kind == 'Int':
        low, high = variable.get('min'), variable.get('max')
        if type(low) is not int or type(high) is not int or high < low:
            raise ValueError('Invalid Int range')
        return high - low + 1
    if kind == 'Bits':
        width = variable.get('width')
        if type(width) is not int or not 1 <= width <= 16:
            raise ValueError('Bits width must be 1..16 for enumeration')
        return 1 << width
    raise ValueError('Unsupported variable type')


def _values(variable):
    kind = variable.get('type')
    if kind == 'Bool':
        return [dict(type='Bool', value=v) for v in (False, True)]
    if kind == 'Int':
        low, high = variable['min'], variable['max']
        if type(low) is not int or type(high) is not int or high < low:
            raise ValueError('Invalid Int range')
        return [dict(type='Int', value=v) for v in range(low, high + 1)]
    if kind == 'Bits':
        width = variable['width']
        if type(width) is not int or not 1 <= width <= 16:
            raise ValueError('Bits width must be 1..16 for enumeration')
        return [dict(type='Bits', width=width, signed=bool(variable.get('signed')), bits=format(n, f'0{width}b'))
                for n in range(1 << width)]
    raise ValueError('Unsupported variable type')


def _truth(text, bindings, diagnostics):
    result = evaluate_condition(text, bindings)
    if result['status'] != 'value' or result['value']['type'] != 'Bool':
        diagnostics.append(dict(code='UNDECIDED', expression=text, status=result['status'],
                                detail=result['diagnostics'][:3]))
        return None
    return result['value']['value']


def _show(value):
    return value['value'] if value['type'] != 'Bits' else value['bits']


def solve(task):
    """task: dict(id, kind, variables{name: domain}, domain?[conditions], assumptions[{id, expr, reviewState}],
    queries[exprs], maxAssignments?, timeoutMs?)."""
    if task.get('kind') not in KINDS:
        raise ValueError('Unknown task kind')
    variables = task.get('variables') or {}
    queries = list(task.get('queries') or [])
    need = {'satisfiability': 1, 'gap': 1, 'inclusion': 2, 'equivalence': 2, 'overlap': 2}[task['kind']]
    if len(queries) < need or (task['kind'] in ('inclusion', 'equivalence') and len(queries) != 2):
        raise ValueError('Wrong number of queries')
    names = sorted(variables)
    size = 1
    for name in names:
        size *= _size(variables[name])
    limit = task.get('maxAssignments', 100000)
    deadline = time.monotonic() + task.get('timeoutMs', 5000) / 1000
    digest = sha256(json.dumps(task, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()
    approved = [a for a in task.get('assumptions', []) if a.get('reviewState') == 'approved']
    diagnostics = [dict(code='ASSUMPTION_UNAPPROVED', assumption=a.get('id'))
                   for a in task.get('assumptions', []) if a.get('reviewState') != 'approved']
    legal = list(task.get('domain', [])) + [a['expr'] for a in approved]
    base = dict(taskId=task.get('id'), kind=task['kind'], scope='bounded', solverVersion=SOLVER_VERSION,
                inputDigest=digest, usedAssumptions=[a.get('id') for a in approved], searchSpace=size)

    def finish(status, assumption_status, witness=None, scanned=0):
        return dict(base, status=status, assumptionStatus=assumption_status, witness=witness,
                    diagnostics=diagnostics, scanned=scanned)

    if size > limit:
        diagnostics.append(dict(code='SEARCH_SPACE_LIMIT', size=size, limit=limit))
        return finish('timeout', 'unknown')

    domains = [_values(variables[name]) for name in names]  # only after the size limit has been checked
    legal_seen, undecided, scanned, found = False, False, 0, None
    for combo in product(*domains):
        if time.monotonic() > deadline:
            diagnostics.append(dict(code='TIMEOUT', scanned=scanned))
            return finish('timeout', 'consistent' if legal_seen else 'unknown', scanned=scanned)
        scanned += 1
        bindings = dict(zip(names, combo))
        flags = [_truth(text, bindings, diagnostics) for text in legal]
        if any(flag is None for flag in flags):
            undecided = True
            continue
        if not all(flags):
            continue
        legal_seen = True
        values = [_truth(text, bindings, diagnostics) for text in queries]
        if any(v is None for v in values):
            undecided = True
            continue
        kind = task['kind']
        hit = {'satisfiability': lambda: values[0], 'overlap': lambda: all(values), 'gap': lambda: not any(values),
               'inclusion': lambda: values[0] and not values[1],
               'equivalence': lambda: values[0] != values[1]}[kind]()
        if hit:
            found = {n: _show(v) for n, v in bindings.items()}
            break
    if found is not None:
        return finish('sat', 'consistent', found, scanned)
    if not legal_seen:
        status = 'unknown' if undecided else 'unsat'
        diagnostics.append(dict(code='EMPTY_LEGAL_REGION' if not undecided else 'LEGAL_REGION_UNDECIDED'))
        return finish(status, 'unknown' if undecided else 'inconsistent', scanned=scanned)
    return finish('unknown' if undecided else 'unsat', 'consistent', scanned=scanned)
