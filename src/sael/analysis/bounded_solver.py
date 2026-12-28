"""Bounded finite-domain solver over expr_eval (L04 / REM-034, docs/91 §8.1-8.3).

Not SAT/SMT: it enumerates the declared finite domains. Consequently
  sat      - a witness was found and re-evaluated,
  unsat    - the whole declared domain was enumerated, every evaluation was decided; scope is
             always "bounded" and never an unbounded proof,
  unknown  - some evaluation was unknown/unsupported/error (4-state, unobserved, unsupported syntax),
  timeout  - the enumeration budget ran out; never reported or cached as unsat.
Only approved assumptions are used. Nothing here is verified evidence or a requirement exclusion.
"""
from copy import deepcopy
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
import json
import time

from expr_eval import evaluate_condition

SOLVER_VERSION = 'enum-1'
KINDS = ('satisfiability', 'overlap', 'gap', 'inclusion', 'equivalence', 'expectation_conflict')
STATUSES = ('sat', 'unsat', 'unknown', 'timeout', 'error', 'canceled', 'unsupported')  # docs/91 §8.2
RUN_RECORD_VERSION = 'solver-run-1'


def _reproduction(entry, task, digest):
    """Replay record: the exact input and engine version that produced the result (not a spec'd schema)."""
    return dict(entry=entry, solverVersion=SOLVER_VERSION, inputDigest=digest, task=deepcopy(task),
                replay=f'bounded_solver.{entry}(task)',
                steps=['load task from this record', f'call bounded_solver.{entry}(task)',
                       'compare status, witness and inputDigest with the stored result'])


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


def _digest(task):
    return sha256(json.dumps(task, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def _value_at(variable, ordinal):
    kind = variable['type']
    if kind == 'Bool':
        return dict(type='Bool', value=bool(ordinal))
    if kind == 'Int':
        return dict(type='Int', value=variable['min'] + ordinal)
    width = variable['width']
    return dict(type='Bits', width=width, signed=bool(variable.get('signed')),
                bits=format(ordinal, f'0{width}b'))


def _combinations(variables):
    """Enumerate without materializing the individual domains or their product."""
    sizes = [_size(variable) for variable in variables]
    digits = [0] * len(sizes)
    while True:
        yield tuple(_value_at(variable, digit) for variable, digit in zip(variables, digits))
        for index in range(len(digits) - 1, -1, -1):
            digits[index] += 1
            if digits[index] < sizes[index]:
                break
            digits[index] = 0
        else:
            return


def _from_shown(variable, value):
    kind = variable['type']
    if kind == 'Bits':
        return dict(type=kind, width=variable['width'], signed=bool(variable.get('signed')), bits=value)
    return dict(type=kind, value=value)


def _truth(text, bindings, diagnostics):
    result = evaluate_condition(text, bindings)
    if result['status'] != 'value' or result['value']['type'] != 'Bool':
        if len(diagnostics) < 64:
            diagnostics.append(dict(code='UNDECIDED', expression=text, status=result['status'],
                                    detail=result['diagnostics'][:3]))
        elif len(diagnostics) == 64:
            diagnostics.append(dict(code='DIAGNOSTICS_TRUNCATED'))
        return None
    return result['value']['value']


def _show(value):
    return value['value'] if value['type'] != 'Bits' else value['bits']


def solve(task, cancel=None):
    """task: dict(id, kind, variables{name: domain}, domain?[conditions], assumptions[{id, expr, reviewState}],
    queries[exprs], maxAssignments?, timeoutMs?). cancel: optional callable; when it returns true the
    enumeration stops and a partial 'canceled' result is returned (never unsat, never cached)."""
    if task.get('kind') not in KINDS:
        raise ValueError('Unknown task kind')
    variables = task.get('variables') or {}
    queries = list(task.get('queries') or [])
    need = {'satisfiability': 1, 'gap': 0, 'inclusion': 2, 'equivalence': 2, 'overlap': 2,
            'expectation_conflict': 2}[task['kind']]  # an empty rule set is allowed for gap: OR() is false
    if len(queries) < need or (task['kind'] in ('inclusion', 'equivalence', 'satisfiability') and len(queries) != need):
        raise ValueError('Wrong number of queries')
    expectations = task.get('expectations')
    if task['kind'] == 'expectation_conflict' and (not isinstance(expectations, list)
                                                    or len(expectations) != len(queries)):
        raise ValueError('expectation_conflict needs one expectation per condition')
    names = sorted(variables)
    size = 1
    for name in names:
        size *= _size(variables[name])
    limit = task.get('maxAssignments', 100000)
    deadline = time.monotonic() + task.get('timeoutMs', 5000) / 1000
    digest = _digest(task)
    approved = [a for a in task.get('assumptions', []) if a.get('reviewState') == 'approved']
    diagnostics = [dict(code='ASSUMPTION_UNAPPROVED', assumption=a.get('id'))
                   for a in task.get('assumptions', []) if a.get('reviewState') != 'approved']
    legal = list(task.get('domain', [])) + [a['expr'] for a in approved]
    base = dict(taskId=task.get('id'), kind=task['kind'], scope='bounded', solverVersion=SOLVER_VERSION,
                inputDigest=digest, usedAssumptions=[a.get('id') for a in approved], searchSpace=size,
                reproduction=_reproduction('solve', task, digest))

    def finish(status, assumption_status, witness=None, scanned=0):
        # Downstream coverage PASS is allowed only when D and A are known to be jointly satisfiable.
        return dict(base, status=status, assumptionStatus=assumption_status, witness=witness,
                    diagnostics=diagnostics, scanned=scanned, reproduction=_reproduction('solve', task, digest),
                    downstreamCoverageAllowed=assumption_status == 'consistent' and status in ('sat', 'unsat'),
                    regionNote='result holds only inside the stated legal region D and approved assumptions A')

    # Expectations are compared only for the same observation point, type and time; nothing is inferred.
    comparable = []
    if task['kind'] == 'expectation_conflict':
        keys = [tuple(e.get(k) if isinstance(e, dict) else None for k in ('observation', 'type', 'time'))
                for e in expectations]
        for i in range(len(queries)):
            for j in range(i + 1, len(queries)):
                if None not in keys[i] and keys[i] == keys[j] and 'value' in expectations[i]                         and 'value' in expectations[j]:
                    if expectations[i]['value'] != expectations[j]['value']:
                        comparable.append((i, j))
                else:
                    diagnostics.append(dict(code='EXPECTATION_NOT_COMPARABLE', pair=[i, j]))

    if size > limit:
        diagnostics.append(dict(code='SEARCH_SPACE_LIMIT', size=size, limit=limit))
        return finish('timeout', 'unknown')

    legal_seen, undecided, scanned, found = False, False, 0, None
    for combo in _combinations([variables[name] for name in names]):
        if time.monotonic() > deadline:
            diagnostics.append(dict(code='TIMEOUT', scanned=scanned))
            return finish('timeout', 'consistent' if legal_seen else 'unknown', scanned=scanned)
        if cancel is not None and cancel():
            diagnostics.append(dict(code='CANCELED', scanned=scanned))
            return finish('canceled', 'consistent' if legal_seen else 'unknown', scanned=scanned)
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
        pairs = [(i, j) for i in range(len(values)) for j in range(i + 1, len(values))]
        hit = {'satisfiability': lambda: values[0], 'gap': lambda: not any(values),
               'overlap': lambda: any(values[i] and values[j] for i, j in pairs),
               'expectation_conflict': lambda: any(values[i] and values[j] for i, j in comparable),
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
    if task['kind'] == 'expectation_conflict' and not comparable:
        diagnostics.append(dict(code='NO_COMPARABLE_EXPECTATIONS'))
        return finish('unknown', 'consistent', scanned=scanned)  # nothing was evaluated, so not unsat
    return finish('unknown' if undecided else 'unsat', 'consistent', scanned=scanned)


def _path_witness(names, in_names, states_path, inputs_path):
    steps = []
    for t, state in enumerate(states_path):
        step = dict(zip(names, state))
        if t < len(inputs_path):
            step.update(zip(in_names, inputs_path[t]))
        steps.append(step)
    return steps


def reach(model, cancel=None):
    """Bounded reachability by layers (docs/91 §8.4): each length j in 0..k is examined, so a path
    that reaches the target earlier than k is found. unsat means no state satisfying the target is
    reachable within k steps *in this finite model* (scope=bounded); it never excludes a requirement.

    model: dict(id, states{name: domain}, inputs{name: domain}?, initial[expr], transition[expr] over the
    current names, the input names and `next_<state>` names, target expr, bound k, maxAssignments?, timeoutMs?).
    Only approved assumptions (reviewState=approved) restrict transitions.
    """
    states, inputs = model.get('states') or {}, model.get('inputs') or {}
    bound = model.get('bound')
    if (type(bound) is not int or not 0 <= bound <= 64 or not states or set(states) & set(inputs)
            or any(str(n).startswith('next_') for n in (*states, *inputs))):
        raise ValueError('Invalid reachability model')  # next_* is reserved for next-state names
    # The condition solver's declaration gate also applies to reachability.
    # Otherwise _size would silently enumerate only 0/1 for a four-state
    # declaration and could report a spurious witness or bounded UNSAT.
    from solver_target import classify_variable
    issues = [dict(issue, variable=name, role=role)
              for role, variables in (('state', states), ('input', inputs))
              for name, declaration in sorted(variables.items())
              for issue in classify_variable(declaration)]
    if issues:
        digest = _digest(model)
        status = 'unsupported' if any(i['status'] == 'unsupported' for i in issues) else 'unknown'
        return dict(taskId=model.get('id'), kind='reachability', scope='bounded', bound=bound,
                    solverVersion=SOLVER_VERSION, inputDigest=digest, status=status,
                    assumptionStatus='unknown', witness=None, diagnostics=issues, started=False,
                    reproduction=_reproduction('reach', model, digest))
    names, in_names = sorted(states), sorted(inputs)
    sizes = [_size(states[n]) for n in names]
    in_sizes = [_size(inputs[n]) for n in in_names]
    state_count = 1
    for size in sizes:
        state_count *= size
    input_count = 1
    for size in in_sizes:
        input_count *= size
    limit = model.get('maxAssignments', 100000)
    # Worst case evaluations. The initial scan alone visits every state, so the limit applies even at bound 0.
    cost = state_count + state_count * state_count * input_count * bound
    # A transition model selects its assumptions by reference. Legacy inline models
    # without assumptionRefs continue to use their supplied approved assumptions.
    assumptions = model.get('assumptions', [])
    selected = set(model.get('assumptionRefs') or []) if 'assumptionRefs' in model else None
    relevant = [a for a in assumptions if selected is None or a.get('id') in selected]
    approved = [a for a in relevant if a.get('reviewState') == 'approved']
    diagnostics = [dict(code='ASSUMPTION_UNAPPROVED', assumption=a.get('id'))
                   for a in relevant if a.get('reviewState') != 'approved']
    digest = sha256(json.dumps(model, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()
    base = dict(taskId=model.get('id'), kind='reachability', scope='bounded', bound=bound,
                solverVersion=SOLVER_VERSION, inputDigest=digest, stateSpace=state_count,
                reproduction=_reproduction('reach', model, digest))

    for key in ('domainRef', 'sourceLayer', 'assumptionRefs'):
        if key in model:
            base[key] = model[key]

    assumption_status = 'unknown'

    def finish(status, **extra):
        if status == 'unsat' and assumption_status != 'consistent':
            status = 'unknown'  # an empty search under contradictory assumptions decides nothing
            diagnostics.append(dict(code='ASSUMPTION_NOT_CONSISTENT', status=assumption_status))
        return dict(base, status=status, assumptionStatus=assumption_status, diagnostics=diagnostics,
                    reproduction=_reproduction('reach', model, digest), **extra)

    known = {a.get('id'): a.get('reviewState') for a in model.get('assumptions', [])}
    unresolved = [r for r in model.get('assumptionRefs') or [] if known.get(r) != 'approved']
    if unresolved:
        diagnostics += [dict(code='UNRESOLVED_REF' if r not in known else 'ASSUMPTION_NOT_APPROVED', ref=r)
                        for r in unresolved]
        return finish('unknown', witness=None, started=False)

    # Undefined parts are never completed (no "all states initial", no self-loop): the search does not start.
    initial = model.get('initial')
    transition = model.get('transition')
    if isinstance(model.get('domainRef'), (list, tuple, set)):
        diagnostics.append(dict(code='MULTIPLE_DOMAINS_UNSUPPORTED'))
        return finish('unsupported', witness=None)
    if not isinstance(initial, list) or not initial:
        diagnostics.append(dict(code='INITIAL_STATE_UNDEFINED'))
        return finish('unknown', witness=None, started=False)
    if not isinstance(model.get('target'), str) or not model['target'].strip():
        diagnostics.append(dict(code='TARGET_UNDEFINED'))
        return finish('unknown', witness=None, started=False)
    if bound > 0 and (not isinstance(transition, list) or not transition):
        diagnostics.append(dict(code='TRANSITION_UNDEFINED'))
        return finish('unknown', witness=None, started=False)

    if cost > limit:
        diagnostics.append(dict(code='SEARCH_SPACE_LIMIT', size=cost, limit=limit))
        return finish('timeout', witness=None)
    deadline = time.monotonic() + model.get('timeoutMs', 5000) / 1000
    state_domains = [states[n] for n in names]
    input_domains = [inputs[n] for n in in_names]
    undecided = False

    def bind(values, extra=None):
        return dict(zip(names, values), **(extra or {}))

    def consistent_assumptions():
        if not approved:
            return 'consistent'
        if state_count * state_count * input_count > limit:
            diagnostics.append(dict(code='ASSUMPTION_SEARCH_LIMIT', limit=limit))
            return 'unknown'
        pending = False
        for s in _combinations(state_domains):
            for i in _combinations(input_domains):
                for n in _combinations(state_domains):
                    if (cancel is not None and cancel()) or time.monotonic() > deadline:
                        return 'unknown'
                    env = {**dict(zip(names, s)), **dict(zip(in_names, i)),
                           **{'next_' + m: v for m, v in zip(names, n)}}
                    decisions = [_truth(a['expr'], env, diagnostics) for a in approved]
                    if all(d is True for d in decisions):
                        return 'consistent'
                    pending = pending or any(d is None for d in decisions)
        return 'unknown' if pending else 'inconsistent'

    assumption_status = consistent_assumptions()

    layer = {}
    for combo in _combinations(state_domains):
        if cancel is not None and cancel():
            diagnostics.append(dict(code='CANCELED', step=0))
            return finish('canceled', witness=None)
        if time.monotonic() > deadline:
            diagnostics.append(dict(code='TIMEOUT', step=0))
            return finish('timeout', witness=None)
        decisions = [_truth(t, bind(combo), diagnostics) for t in model.get('initial', [])]
        if any(d is None for d in decisions):
            undecided = True
        elif all(decisions):
            key = tuple(_show(v) for v in combo)
            layer[key] = ((key,), ())
    if not layer:
        diagnostics.append(dict(code='INITIAL_SET_EMPTY', undecided=undecided))
        return finish('unknown', witness=None)

    def state_values(key):
        return tuple(_from_shown(states[name], value) for name, value in zip(names, key))

    seen = set(layer)
    for step in range(bound + 1):
        for key, (states_path, inputs_path) in layer.items():
            if cancel is not None and cancel():
                diagnostics.append(dict(code='CANCELED', step=step))
                return finish('canceled', witness=None, exploredThrough=step - 1)
            if time.monotonic() > deadline:
                diagnostics.append(dict(code='TIMEOUT', step=step))
                return finish('timeout', witness=None, exploredThrough=step - 1)
            hit = _truth(model['target'], bind(state_values(key)), diagnostics)
            if hit is None:
                undecided = True
            elif hit:
                if assumption_status != 'consistent':
                    diagnostics.append(dict(code='ASSUMPTION_NOT_CONSISTENT', status=assumption_status))
                    return finish('unknown', witness=None)
                return finish('sat', witness=_path_witness(names, in_names, states_path, inputs_path), length=step)
        if step == bound:
            break
        following = {}
        for key, (states_path, inputs_path) in layer.items():
            for in_combo in _combinations(input_domains):
                for next_combo in _combinations(state_domains):
                    if cancel is not None and cancel():
                        diagnostics.append(dict(code='CANCELED', step=step))
                        return finish('canceled', witness=None)
                    if time.monotonic() > deadline:
                        diagnostics.append(dict(code='TIMEOUT', step=step))
                        return finish('timeout', witness=None)
                    nxt = tuple(_show(v) for v in next_combo)
                    if nxt in seen:
                        continue
                    env = bind(state_values(key), dict(zip(in_names, in_combo)))
                    env.update({'next_' + n: v for n, v in zip(names, next_combo)})
                    decisions = [_truth(t, env, diagnostics) for t in list(model.get('transition', [])) +
                                 [a['expr'] for a in approved]]
                    if any(d is None for d in decisions):
                        undecided = True
                    elif all(decisions):
                        move = tuple(_show(v) for v in in_combo)
                        following.setdefault(nxt, (states_path + (nxt,), inputs_path + (move,)))
        seen |= set(following)
        layer = following
        if not layer:
            break
    return finish('unknown' if undecided else 'unsat', witness=None)


def _task_digest(repro):
    if repro['entry'] == 'run_task':
        resolved = repro.get('resolved')
        return None if resolved is None else _digest(dict(task=repro['task'], **resolved))
    return _digest(repro['task'])


def _is_executed(result):
    """A decided result must replay to the same status, witness and digest. An undecided one (canceled,
    timeout, ...) cannot be replayed to its own status, so its digest must match its recorded task.
    A result from another solver version cannot be replayed by this engine and is checked by digest only."""
    repro = result.get('reproduction')
    if not (isinstance(repro, dict) and repro.get('entry') in ('solve', 'reach', 'run_task') and 'task' in repro
            and repro.get('inputDigest') == result.get('inputDigest')
            and repro.get('solverVersion') == result.get('solverVersion')):
        return False
    if result['status'] in ('sat', 'unsat') and repro['solverVersion'] == SOLVER_VERSION:
        return replay(dict(result=result))['reproduced']
    return _task_digest(repro) == result['inputDigest']


def save_run(directory, result, oracle=None):
    """Persist a result with its reproduction steps; the same format for solve, reach and run_task results.
    Every status is saved (a failed or undecided run is evidence too); nothing is saved as verified.
    A result that cannot be replayed or whose digest does not match its own task is refused as not executed.
    An independent oracle, when given, is stored beside the result with whether it agrees.
    A saved run is never overwritten by a different result or oracle."""
    if not isinstance(result, dict) or result.get('status') not in STATUSES or not _is_executed(result):
        raise ValueError('Not an executed solver result')
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    record = dict(recordVersion=RUN_RECORD_VERSION, savedAt=datetime.now(timezone.utc).isoformat(), result=result)
    if oracle is not None:
        if not isinstance(oracle, dict) or 'status' not in oracle:
            raise ValueError('Oracle needs a status')
        if 'inputDigest' in oracle and oracle['inputDigest'] != result['inputDigest']:
            raise ValueError('Oracle belongs to another input')
        agrees = oracle['status'] == result['status'] and oracle.get('witness') == json.loads(json.dumps(result.get('witness')))
        record.update(oracle=dict(oracle), oracleAgrees=agrees)
    target = folder / f"run-{result['inputDigest'][:16]}-{result['solverVersion']}-{result['status']}.json"
    if target.exists():
        saved = load_run(target)
        if saved['result'] != json.loads(json.dumps(result)) or saved.get('oracle') != record.get('oracle'):
            raise FileExistsError('A saved run with this name holds a different result or oracle')
        return target
    _write_record(target, record)
    return target


def _write_record(target, record):
    scratch = target.with_suffix('.tmp')
    scratch.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    scratch.replace(target)  # no half-written record is ever visible


def mark_stale_runs(directory, solver_version, snapshot_id=None, profile_id=None):
    """Flag saved runs made by another solver version, or for another snapshot/profile, as stale.
    Their result and history are kept unchanged. A snapshot/profile is compared only when the run recorded one."""
    folder = Path(directory)
    if not folder.is_dir():
        return 0
    marked = 0
    for path in sorted(folder.glob('run-*.json')):
        record = load_run(path)
        result = record['result']
        if record.get('stale'):
            continue
        if result.get('solverVersion') != solver_version:
            reason = 'SOLVER_VERSION_CHANGED'
        elif snapshot_id is not None and result.get('snapshotId') not in (None, snapshot_id):
            reason = 'SNAPSHOT_CHANGED'
        elif profile_id is not None and result.get('profileId') not in (None, profile_id):
            reason = 'PROFILE_CHANGED'
        else:
            continue
        record.update(stale=True, staleReason=reason, currentSolverVersion=solver_version)
        _write_record(path, record)
        marked += 1
    return marked


def load_run(path):
    record = json.loads(Path(path).read_text(encoding='utf-8'))
    if record.get('recordVersion') != RUN_RECORD_VERSION or 'result' not in record:
        raise ValueError('Unknown run record')
    return record


def _resolved_inputs(task, resolved):
    """Rebuild the exprs and models that run_task was given from what its reproduction recorded."""
    refs = task['queryExprRef'] if isinstance(task['queryExprRef'], list) else [task['queryExprRef']]
    exprs = dict(zip(refs, resolved['queries']))
    approved = [a for a in task['assumptions'] if a['reviewState'] == 'approved']
    exprs.update((a['exprRef'], r['expr']) for a, r in zip(approved, resolved['assumptions']))
    key = task['transitionModelRef'] if task['kind'] == 'reachability' else task['modelDigest']
    return exprs, {key: resolved['model']}


def replay(record):
    """Re-run the stored reproduction and report whether status, witness and digest are unchanged."""
    stored = record['result']
    repro = stored['reproduction']
    if repro.get('solverVersion') != SOLVER_VERSION:
        return dict(reproduced=False, reason='SOLVER_VERSION_DIFFERS')
    if repro['entry'] == 'run_task':
        import solver_reachability
        if repro.get('resolved') is None:
            return dict(reproduced=False, reason='ENTRY_NOT_REPLAYABLE')
        task = deepcopy(repro['task'])
        exprs, models = _resolved_inputs(task, repro['resolved'])
        again = solver_reachability.run_task(task, exprs, models)
    else:
        runner = {'solve': solve, 'reach': reach}.get(repro['entry'])
        if runner is None:
            return dict(reproduced=False, reason='ENTRY_NOT_REPLAYABLE')
        again = runner(deepcopy(repro['task']))
    same = all(again.get(k) == stored.get(k) for k in ('status', 'witness', 'inputDigest'))
    return dict(reproduced=same, reason=None if same else 'RESULT_DIFFERS', result=again)


class SolverCache:
    """Result cache keyed by snapshot, profile, solver version and the digest of the whole task (SOL-D08).

    Only decided results (sat/unsat) are stored: a timeout or unknown is never remembered as an answer.
    A result computed for another snapshot/profile/solver version is never returned; stale entries of a
    replaced snapshot can be dropped explicitly.
    """

    def __init__(self, max_entries=256):
        self.max_entries, self._items = max_entries, {}

    @staticmethod
    def key(task, result):
        snapshot, profile = task.get('snapshotId'), task.get('profileId')
        if not snapshot or not profile:
            raise ValueError('Task needs snapshotId and profileId to be cached')
        return snapshot, profile, result['solverVersion'], result['inputDigest']

    def get(self, task):
        """Return the stored result for exactly this task, or None. Never solves."""
        probe = dict(solverVersion=SOLVER_VERSION, inputDigest=_digest(task))
        found = self._items.get(self.key(task, probe))
        return deepcopy(found) if found is not None else None

    def put(self, task, result):
        if result['status'] not in ('sat', 'unsat'):
            return False
        if len(self._items) >= self.max_entries:
            self._items.pop(next(iter(self._items)))
        self._items[self.key(task, result)] = deepcopy(result)  # callers must not alias the stored entry
        return True

    def invalidate(self, snapshot_id=None, profile_id=None):
        stale = [k for k in self._items if (snapshot_id is None or k[0] == snapshot_id)
                 and (profile_id is None or k[1] == profile_id)]
        for key in stale:
            del self._items[key]
        return len(stale)

    def solve(self, task, solver=None):
        cached = self.get(task)
        if cached is not None:
            return dict(cached, cached=True)  # get() already returned a private copy
        result = (solver or solve)(task)
        self.put(task, result)
        return dict(deepcopy(result), cached=False)
