"""SolverTask / SolverResult contract over bounded_solver (docs/91 §8.2, review draft).

Not a formal schema. Refs are resolved through caller-supplied tables; the engine is the finite-domain
enumerator in bounded_solver, so unbounded proofs are never reported and no proof artifact is produced.
"""
from copy import deepcopy
from hashlib import sha256
import itertools
import json
import multiprocessing
import queue as queue_module
import time

import bounded_solver
import solver_target
from bounded_solver import SolverCache, SOLVER_VERSION, _combinations, _digest, _from_shown, _size, _truth
from expr_eval import evaluate_condition

KINDS = ('satisfiability', 'overlap', 'gap', 'equivalence', 'inclusion', 'expectation_conflict',
         'reachability', 'invariant_bounded')
STATUSES = ('sat', 'unsat', 'unknown', 'timeout', 'error', 'canceled', 'unsupported')
SCOPES = ('condition_only', 'bounded', 'unbounded')
ASSUMPTION_STATUSES = ('consistent', 'inconsistent', 'unknown')
REQUIRED = ('id', 'kind', 'snapshotId', 'profileId', 'modelDigest', 'queryExprRef',
            'timeoutMs', 'resourceLimit', 'adapterVersion')
ASSUMPTION_FIELDS = ('id', 'exprRef', 'origin', 'sourceAnchorRefs', 'reviewState')
ENGINE_KINDS = ('satisfiability', 'overlap', 'gap', 'equivalence', 'inclusion', 'expectation_conflict')


def validate_task(task):
    """Return a list of problem strings; empty means the task is well formed."""
    if not isinstance(task, dict):
        return ['task must be an object']
    problems = [f'missing {k}' for k in REQUIRED if task.get(k) in (None, '', [])
                and not (k == 'queryExprRef' and task.get('kind') == 'gap' and task.get(k) == [])]
    for key in ('id', 'kind', 'snapshotId', 'profileId', 'modelDigest', 'adapterVersion'):
        if key in task and (not isinstance(task[key], str) or not task[key].strip()):
            problems.append(f'{key} must be a non-empty string')
    refs = task.get('queryExprRef')
    if not ((isinstance(refs, str) and refs.strip()) or
            (isinstance(refs, list) and (refs or task.get('kind') == 'gap')
             and all(isinstance(r, str) and r.strip() for r in refs))):
        problems.append('queryExprRef must contain non-empty references')
    if task.get('kind') is not None and task['kind'] not in KINDS:
        problems.append('unknown kind')
    count = len(refs) if isinstance(refs, list) else 1 if isinstance(refs, str) and refs.strip() else 0
    kind = task.get('kind')
    exact = {'satisfiability': 1, 'equivalence': 2, 'inclusion': 2,
             'reachability': 1, 'invariant_bounded': 1}
    if isinstance(kind, str) and kind in exact and count != exact[kind]:
        problems.append(f'{kind} requires exactly {exact[kind]} query references')
    if kind in ('overlap', 'expectation_conflict') and count < 2:
        problems.append(f'{kind} requires at least two query references')
    if task.get('kind') == 'expectation_conflict':
        expectations = task.get('expectations')
        count = len(refs) if isinstance(refs, list) else 1
        if (not isinstance(expectations, list) or len(expectations) != count or count < 2
                or not all(isinstance(e, dict) for e in expectations)):
            problems.append('expectation_conflict needs one expectation per condition and at least two conditions')
    if not isinstance(task.get('assumptions'), list):
        problems.append('assumptions must be a list')
    else:
        ids = set()
        for i, a in enumerate(task['assumptions']):
            if not isinstance(a, dict):
                problems.append(f'assumption {i} must be an object')
                continue
            problems += [f'assumption {i} missing {k}' for k in ASSUMPTION_FIELDS
                         if a.get(k) is None or (a[k] == '' or (a[k] == [] and k != 'sourceAnchorRefs'))]
            for key in ('id', 'exprRef', 'origin', 'reviewState'):
                if key in a and (not isinstance(a[key], str) or not a[key].strip()):
                    problems.append(f'assumption {i} {key} must be a non-empty string')
            if isinstance(a.get('id'), str):
                if a['id'] in ids:
                    problems.append(f'duplicate assumption id {a["id"]}')
                ids.add(a['id'])
            anchors = a.get('sourceAnchorRefs')
            if not isinstance(anchors, list) or not all(isinstance(r, str) and r.strip() for r in anchors):
                problems.append(f'assumption {i} sourceAnchorRefs must be a list of references')
    for key in ('timeoutMs', 'resourceLimit'):
        if key in task and (type(task[key]) is not int or task[key] <= 0):
            problems.append(f'{key} must be a positive integer')
    ref = task.get('transitionModelRef')
    if ref is not None and not (isinstance(ref, str) and ref.strip()):
        problems.append('transitionModelRef must be a non-empty string')
    if 'bound' in task and (type(task['bound']) is not int or task['bound'] < 0):
        problems.append('bound must be a non-negative integer')
    elif 'bound' in task and task['bound'] > 64:
        problems.append('bound exceeds the bounded engine limit of 64')
    if task.get('kind') in ('reachability', 'invariant_bounded'):
        if not ref:
            problems.append('transitionModelRef required')
        if 'bound' not in task:
            problems.append('bound required')
    return problems


# docs/91 §8.4 TransitionModel field -> engine (bounded_solver.reach) field. Either name is accepted.
TRANSITION_MODEL_FIELDS = dict(stateRefs='states', inputRefs='inputs', initialPredicate='initial',
                               transitionPredicate='transition', domainRef='domainRef',
                               assumptionRefs='assumptionRefs', sourceLayer='sourceLayer')


def normalize_transition_model(model):
    """Return (engine-named model, problems). Presence of initial/transition is left to the engine, which
    answers unknown without starting; nothing is completed here."""
    if not isinstance(model, dict):
        return None, ['transition model must be an object']
    problems, out = [], dict(model)
    for spec_name, engine_name in TRANSITION_MODEL_FIELDS.items():
        if spec_name == engine_name or spec_name not in model:
            continue
        if engine_name in model:
            problems.append(f'{spec_name} and {engine_name} are both given')
        out[engine_name] = out.pop(spec_name)
    for key in ('states', 'inputs'):
        if key in out and not isinstance(out[key], dict):
            problems.append(f'{key} must be an object of domains')
    for key in ('initial', 'transition', 'assumptionRefs'):
        if key in out and (not isinstance(out[key], list) or not all(isinstance(x, str) for x in out[key])):
            problems.append(f'{key} must be a list of strings')
    for key in ('domainRef', 'sourceLayer'):
        if key == 'domainRef' and isinstance(out.get(key), (list, tuple, set)):
            continue  # several domains: the engine answers unsupported
        if key in out and (not isinstance(out[key], str) or not out[key]):
            problems.append(f'{key} must be a non-empty string')
    return out, problems


def _result(task, status, scope=None, assumption_status='unknown', witness=None, diagnostics=None,
            started=None, digest=None, version=None):
    if scope is None:
        kind = task.get('kind') if isinstance(task, dict) else None
        scope = 'condition_only' if kind in ENGINE_KINDS else 'bounded'
    if scope not in SCOPES or scope == 'unbounded':
        scope = 'bounded'  # the initial M3 provides no unbounded proof
    task_id = task.get('id') if isinstance(task, dict) else None
    elapsed = int((time.monotonic() - started) * 1000) if started else 0
    return dict(taskId=task_id, kind=task.get('kind') if isinstance(task, dict) else None,
                bound=task.get('bound') if isinstance(task, dict) else None,
                snapshotId=task.get('snapshotId') if isinstance(task, dict) else None,
                profileId=task.get('profileId') if isinstance(task, dict) else None,
                status=status, scope=scope, assumptionStatus=assumption_status,
                witness=witness, proofArtifactRef=None, diagnostics=diagnostics or [], elapsedMs=elapsed,
                inputDigest=digest or '', solverVersion=version or bounded_solver.SOLVER_VERSION,
                independentlyChecked=False,  # solver report only: no proof artifact was checked
                lane='solver', executionEvidence=False)  # witnesses are never RTL simulation evidence (SOL-D09)


def _witness(raw, variables):
    return [dict(variableId=n, type=(variables.get(n) or {}).get('type'), value=v, time=0)
            for n, v in sorted(raw.items())]


def _resolved(task, exprs, models):
    """What the task's references resolve to; unresolved parts are None."""
    refs = task['queryExprRef'] if isinstance(task['queryExprRef'], list) else [task['queryExprRef']]
    model_key = task['transitionModelRef'] if task['kind'] == 'reachability' else task['modelDigest']
    model = models.get(model_key)
    if task['kind'] == 'reachability' and isinstance(model, dict):
        model = normalize_transition_model(model)[0]
    approved = [dict(id=a['id'], expr=exprs.get(a['exprRef']), reviewState=a['reviewState'])
                for a in task['assumptions'] if a['reviewState'] == 'approved']
    return dict(model=model, queries=[exprs.get(r) for r in refs], assumptions=approved)


def _input_digest(task, exprs, models):
    return bounded_solver._digest(dict(task=task, **_resolved(task, exprs, models)))


VARIABLE_TYPES = ('Bool', 'Int', 'Bits')


def _model_gaps(task, model):
    """Reasons the model cannot back a decision; each one makes the result unknown instead of sat/unsat."""
    gaps = [dict(code='MODEL_SCOPE_MISMATCH', key=k) for k in ('snapshotId', 'profileId')
            if k in model and model[k] != task[k]]
    if task['kind'] == 'reachability':
        declared = {**(model.get('states') or {}), **(model.get('inputs') or {})}
        gaps += [dict(code='MODEL_SCOPE_UNDEFINED', key=k) for k in ('snapshotId', 'profileId')
                 if not isinstance(model.get(k), str) or not model[k].strip()]
        if 'domainRef' not in model:
            gaps.append(dict(code='DOMAIN_UNDEFINED'))
        # initial/transition are reported by the engine as their own undefined codes, so they are not repeated here
        gaps += [dict(code='MODEL_FIELD_MISSING', field=k) for k in ('inputs', 'assumptionRefs', 'sourceLayer')
                 if k not in model]
    else:
        if 'domain' not in model:
            gaps.append(dict(code='LEGAL_DOMAIN_UNDEFINED'))
        declared = model.get('variables') or {}
    gaps += [dict(code='UNSUPPORTED_VARIABLE_TYPE', variable=n) for n, d in declared.items()
             if isinstance(d, dict) and d.get('type') not in VARIABLE_TYPES]
    return gaps


def run_task(task, exprs, models, cancel=None, cache=None):
    """exprs: {exprRef: expression text}; models: {key: dict(variables, domain?)} looked up by modelDigest,
    or a reachability model (states, inputs?, initial, transition) by transitionModelRef.
    An unresolved ref yields unknown, never a guess. Every result carries the resolved inputs as reproduction.
    With cancel, the engine runs in a worker that is stopped on cancel and its partial is kept in cache."""
    result = _run_task(task, exprs, models, cancel, cache)
    resolved = _resolved(task, exprs, models) if not validate_task(task) else None
    return dict(result, reproduction=dict(entry='run_task', solverVersion=result['solverVersion'],
                                          inputDigest=result['inputDigest'], task=deepcopy(task),
                                          resolved=deepcopy(resolved)))


def _engine(kind, payload, cancel, cache):
    if cancel is None:
        return (bounded_solver.reach if kind == 'reach' else bounded_solver.solve)(payload)
    return run_cancellable(kind, payload, cancel=cancel, cache=cache)


def _run_task(task, exprs, models, cancel=None, cache=None):
    started = time.monotonic()
    problems = validate_task(task)
    if problems:
        return _result(task, 'error', started=started, diagnostics=[dict(code='INVALID_TASK', detail=problems)])
    digest = _input_digest(task, exprs, models)
    if cancel is not None and cancel():
        return _result(task, 'canceled', started=started, digest=digest)
    kind = task['kind']
    if kind == 'invariant_bounded':
        return _result(task, 'unsupported', started=started, digest=digest,
                       diagnostics=[dict(code='KIND_NOT_IMPLEMENTED', kind=kind)])
    diagnostics = [dict(code='ASSUMPTION_UNAPPROVED', assumption=a['id'])
                   for a in task['assumptions'] if a['reviewState'] != 'approved']
    approved = []
    for a in task['assumptions']:
        if a['reviewState'] == 'approved':
            if a['exprRef'] not in exprs:
                return _result(task, 'unknown', started=started, digest=digest,
                               diagnostics=diagnostics + [dict(code='UNRESOLVED_REF', ref=a['exprRef'])])
            approved.append(dict(id=a['id'], expr=exprs[a['exprRef']], reviewState='approved'))
    refs = task['queryExprRef'] if isinstance(task['queryExprRef'], list) else [task['queryExprRef']]
    model_key = task['transitionModelRef'] if kind == 'reachability' else task['modelDigest']
    model = models.get(model_key)
    if kind == 'reachability' and model:
        model, model_problems = normalize_transition_model(model)
        if model_problems:
            return _result(task, 'error', started=started, digest=digest,
                           diagnostics=diagnostics + [dict(code='INVALID_TRANSITION_MODEL', detail=model_problems)])
    if kind == 'reachability' and len(refs) != 1:
        return _result(task, 'unknown', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='MULTIPLE_QUERIES_UNSUPPORTED', refs=refs)])
    by_id = {a['id']: a for a in task['assumptions']}
    model_refs = list(model.get('assumptionRefs') or []) if kind == 'reachability' and model else []
    missing = [r for r in refs if r not in exprs] + ([] if model else [model_key])
    missing += [r for r in model_refs if r not in by_id]
    if missing:
        return _result(task, 'unknown', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='UNRESOLVED_REF', ref=m) for m in missing])
    unapproved = [r for r in model_refs if by_id[r]['reviewState'] != 'approved']
    if unapproved:
        return _result(task, 'unknown', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='ASSUMPTION_NOT_APPROVED', ref=r) for r in unapproved])
    if kind == 'reachability':
        diagnostics += [dict(code='ASSUMPTION_NOT_IN_MODEL', assumption=a['id']) for a in approved
                        if a['id'] not in model_refs]
        approved = [a for a in approved if a['id'] in model_refs]
    gaps = _model_gaps(task, model) if model else []
    if gaps:
        return _result(task, 'unknown', started=started, digest=digest, diagnostics=diagnostics + gaps)
    if kind != 'reachability':
        target = solver_target.classify_task(dict(variables=model['variables'], domain=model.get('domain', []),
                                                  assumptions=approved, queries=[exprs[r] for r in refs]))
        if target['status'] != 'supported':
            return _result(task, target['status'], started=started, digest=digest,
                           diagnostics=diagnostics + target['issues'])
    limits = dict(timeoutMs=task['timeoutMs'], maxAssignments=task['resourceLimit'],
                  snapshotId=task['snapshotId'], profileId=task['profileId'])
    try:
        if kind == 'reachability':
            payload = dict(model, id=task['id'], bound=task['bound'], target=exprs[refs[0]],
                           assumptions=approved, **limits)
            raw = _engine('reach', payload, cancel, cache)
        else:
            payload = dict(id=task['id'], kind=kind, variables=model['variables'],
                           domain=model.get('domain', []), assumptions=approved,
                           queries=[exprs[r] for r in refs], **limits)
            if kind == 'expectation_conflict':
                payload['expectations'] = task['expectations']
            raw = _engine('solve', payload, cancel, cache)
        if raw.get('status') == 'sat':
            checked = validate_witness(payload, dict(raw, kind=kind))
            if checked['status'] != 'sat':
                return _result(task, 'error', started=started, digest=digest,
                               diagnostics=diagnostics + checked['diagnostics'])
        if kind == 'reachability':
            declared = {**(model.get('inputs') or {}), **model['states']}
            path = raw.get('witness')
            witness = [dict(variableId=n, type=(declared.get(n) or {}).get('type'), value=v, time=t)
                       for t, step in enumerate(path or []) for n, v in sorted(step.items())] or None
        else:
            witness = _witness(raw['witness'], model['variables']) if raw.get('witness') else None
    except (ValueError, KeyError) as error:
        return _result(task, 'error', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='ENGINE_REFUSED', detail=str(error))])
    if raw['status'] == 'sat' and not witness:
        return _result(task, 'error', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='WITNESS_MISSING')])
    scope = 'bounded' if kind == 'reachability' else 'condition_only'
    return _result(task, raw['status'], scope, raw.get('assumptionStatus', 'unknown'),
                   witness, diagnostics + list(raw.get('diagnostics', [])), started, digest,
                   raw.get('solverVersion'))


# Counterexample, cache and abnormal-end rules (docs/91 §8.5). Nothing here is simulation evidence, and a
# model-derived unreachability is only an exclusion candidate that needs human review.
LANE = 'solver_witness'  # never merged into the RTL simulation waveform lane


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def _steps(witness):
    """Per-time assignments from a raw witness (dict, or list of states) or a run_task witness (variableId/time rows)."""
    if isinstance(witness, dict):
        return [witness]
    if witness and all(isinstance(w, dict) and 'variableId' in w for w in witness):
        by_time = {}
        for w in witness:
            by_time.setdefault(w['time'], {})[w['variableId']] = w['value']
        return [by_time[t] for t in sorted(by_time)]
    return list(witness)


def witness_table(task, result):
    """Convert a sat witness into a time-series table labelled as solver-derived. None when there is no witness."""
    witness = result.get('witness')
    if result.get('status') != 'sat' or witness is None:
        return None
    if (isinstance(witness, list) and witness and isinstance(witness[0], dict)
            and 'variableId' in witness[0] and ('variables' in task or 'states' in task)):
        from .solver_witness_view import project_witness
        return project_witness(task, result)['table']
    steps = _steps(witness)
    names = sorted(steps[0]) if steps else []
    return dict(lane=LANE, origin='solver', simulated=False, evidence=False, taskId=result.get('taskId'),
                snapshotId=result.get('snapshotId'), profileId=result.get('profileId'),
                solverVersion=result.get('solverVersion'), inputDigest=result.get('inputDigest'),
                scope=result.get('scope'), columns=['time'] + names,
                rows=[dict(time=i, **{n: step.get(n) for n in names}) for i, step in enumerate(steps)])


def _in_domain(domain, value):
    _size(domain)
    kind = domain['type']
    if kind == 'Bool':
        return type(value) is bool
    if kind == 'Int':
        return type(value) is int and domain['min'] <= value <= domain['max']
    return (isinstance(value, str) and len(value) == domain['width'] and set(value) <= {'0', '1'})


def _bind(variables, shown):
    """Rebuild typed bindings from displayed values; ValueError if a value is outside its declared domain."""
    if not isinstance(shown, dict):
        raise ValueError('witness must be an object')
    extra = sorted(set(shown) - set(variables))
    if extra:
        raise ValueError('undeclared ' + ', '.join(map(str, extra)))
    bindings = {}
    for name, domain in variables.items():
        if name not in shown:
            raise ValueError('missing ' + name)
        if not _in_domain(domain, shown[name]):
            raise ValueError('out of domain ' + name)
        bindings[name] = _from_shown(domain, shown[name])
    return bindings


def _holds(text, bindings):
    return _truth(text, bindings, [])


def _comparable_pairs(expectations, count):
    if not isinstance(expectations, list) or len(expectations) != count:
        raise ValueError('expectation_conflict needs one expectation per condition')
    keys = [tuple(e.get(k) if isinstance(e, dict) else None for k in ('observation', 'type', 'time'))
            for e in expectations]
    return [(i, j) for i in range(count) for j in range(i + 1, count)
            if None not in keys[i] and keys[i] == keys[j]
            and 'value' in expectations[i] and 'value' in expectations[j]
            and expectations[i]['value'] != expectations[j]['value']]


def validate_witness(task, result):
    """Re-evaluate types and constraints of the witness. A mismatch turns the result into status=error."""
    if result.get('status') != 'sat':
        return result
    problems = []
    try:
        kind = result.get('kind') or task.get('kind') or ('reachability' if 'target' in task else None)
        if kind == 'reachability':
            if result.get('scope', 'bounded') != 'bounded':
                problems.append('reachability result scope mismatch')
            if 'length' in result and (type(result['length']) is not int or
                                       result['length'] != len(result['witness']) - 1):
                problems.append('reported length differs from path')
            problems.extend(_check_path(task, result['witness']))
        else:
            bindings = _bind(task.get('variables') or {}, result['witness'])
            approved = [a['expr'] for a in task.get('assumptions', []) if a.get('reviewState') == 'approved']
            if not all(_holds(t, bindings) is True for t in list(task.get('domain', [])) + approved):
                problems.append('legal region violated')
            values = [_holds(t, bindings) for t in task['queries']]
            if None in values:
                problems.append('query undecided')
            else:
                hit = {'satisfiability': lambda: values[0],
                       'overlap': lambda: any(values[i] and values[j] for i in range(len(values))
                                               for j in range(i + 1, len(values))),
                       'gap': lambda: not any(values), 'inclusion': lambda: values[0] and not values[1],
                       'equivalence': lambda: values[0] != values[1],
                       'expectation_conflict': lambda: any(values[i] and values[j] for i, j in
                                                           _comparable_pairs(task.get('expectations'), len(values)))}[kind]()
                if not hit:
                    problems.append('query not satisfied')
    except (ValueError, KeyError, TypeError) as exc:
        problems.append('invalid witness: %s' % exc)
    if not problems:
        return result
    return dict(result, status='error', witness=None, modelValid=False,
                diagnostics=list(result.get('diagnostics', [])) +
                [dict(code='WITNESS_MODEL_MISMATCH', detail=problems)])


def _check_path(model, path):
    states, inputs = model.get('states') or {}, model.get('inputs') or {}
    if (not isinstance(path, list) or not path or type(model.get('bound')) is not int or
            model['bound'] < 0 or len(path) > model['bound'] + 1):
        return ['path length outside bound']
    if not isinstance(model.get('initial'), list) or not model['initial']:
        return ['initial predicate undefined']
    if len(path) > 1 and (not isinstance(model.get('transition'), list) or not model['transition']):
        return ['transition predicate undefined']
    for entry in path:
        if not isinstance(entry, dict):
            raise ValueError('step must be an object')
        extra = sorted(set(entry) - set(states) - set(inputs))
        if extra:
            raise ValueError('undeclared ' + ', '.join(map(str, extra)))
    steps = [_bind(states, {n: e[n] for n in states if n in e}) for e in path]
    moves = [_bind(inputs, {n: e[n] for n in inputs if n in e}) for e in path[:-1]]
    for name, value in ((n, path[-1][n]) for n in inputs if n in path[-1]):
        if not _in_domain(inputs[name], value):
            return ['out of domain ' + name]
    if not all(_holds(t, steps[0]) is True for t in model.get('initial', [])):
        return ['initial predicate violated']
    selected = set(model['assumptionRefs']) if 'assumptionRefs' in model else None
    if selected is not None:
        available = {a.get('id') for a in model.get('assumptions', []) if a.get('reviewState') == 'approved'}
        if selected - available:
            return ['assumption reference unresolved or unapproved']
    approved = [a['expr'] for a in model.get('assumptions', []) if a.get('reviewState') == 'approved'
                and (selected is None or a.get('id') in selected)]
    rules = list(model.get('transition', [])) + approved
    for i in range(len(steps) - 1):
        env = {**steps[i], **moves[i], **{'next_' + n: v for n, v in steps[i + 1].items()}}
        if not all(_holds(t, env) is True for t in rules):
            return ['transition %d not allowed' % i]
    if _holds(model['target'], steps[-1]) is not True:
        return ['target not met']
    return []


def cache_key(task, solver_version=SOLVER_VERSION, input_digest=None, resolved=None):
    """snapshot / profile / model / assumption / query / bound / solver version / whole-input digest.
    resolved is the reproduction.resolved of a run_task result: SolverTask refs are replaced by their
    content, so the same ref with different expressions or model never shares a key."""
    snapshot, profile = task.get('snapshotId'), task.get('profileId')
    if not snapshot or not profile:
        raise ValueError('Task needs snapshotId and profileId to be cached')
    if resolved is not None:
        model = [task.get('modelDigest'), resolved.get('model')]
        approved = resolved.get('assumptions')
        query = resolved.get('queries')
    else:
        model = task.get('modelDigest') or {k: task.get(k) for k in
                                            ('variables', 'domain', 'states', 'inputs', 'initial', 'transition')}
        approved = sorted((a.get('id'), a.get('expr')) for a in task.get('assumptions', [])
                          if a.get('reviewState') == 'approved')
        query = task.get('queries') if 'queries' in task else task.get('target')
    whole = _digest(task) if input_digest is None else _hash([_digest(task), input_digest])
    return (snapshot, profile, _hash(model), _hash(approved), _hash(query),
            task.get('bound'), solver_version, whole)


def _is_solver_task(task):
    """SolverTask refs are opaque, so their content is only in the resolved digest."""
    return 'queryExprRef' in task


class ReachabilityCache(SolverCache):
    """Decided results only. timeout/unknown/error/canceled are never cached, in particular not as unsat."""

    def __init__(self, max_entries=256):
        super().__init__(max_entries)
        self.partials = {}
        self.history = []

    def get(self, task, input_digest=None, resolved=None):
        if _is_solver_task(task) and input_digest is None and resolved is None:
            return None
        found = self._items.get(cache_key(task, input_digest=input_digest, resolved=resolved))
        return deepcopy(found) if found is not None else None

    def retire_stale(self, solver_version):
        """Move results produced by another solver version out of the cache, keeping them in history as stale."""
        stale = [k for k in self._items if k[6] != solver_version]
        for key in stale:
            record = self._items.pop(key)
            self.history.append(dict(record, stale=True, staleReason='SOLVER_VERSION_CHANGED',
                                     currentSolverVersion=solver_version))
        return len(stale)

    def put(self, task, result, input_digest=None, resolved=None):
        if result['status'] not in ('sat', 'unsat') or result.get('solverVersion') != SOLVER_VERSION:
            return False
        # A direct bounded task has a reproducible digest. Never store a
        # result under another task's key, even if its status is decided.
        if _is_solver_task(task):
            expected = (_digest(dict(task=task, **resolved)) if resolved is not None else input_digest)
            if not expected or result.get('inputDigest') != expected or result.get('taskId') != task.get('id'):
                return False
        else:
            if result.get('inputDigest') != _digest(task) or result.get('taskId') != task.get('id'):
                return False
            if result['status'] == 'sat' and validate_witness(task, result)['status'] != 'sat':
                return False
        if len(self._items) >= self.max_entries:
            self._items.pop(next(iter(self._items)))
        self._items[cache_key(task, input_digest=input_digest, resolved=resolved)] = deepcopy(result)
        return True

    def invalidate(self, snapshot_id=None, profile_id=None):
        stale = [k for k in self._items if (snapshot_id is None or k[0] == snapshot_id)
                 and (profile_id is None or k[1] == profile_id)]
        for key in stale:
            record = self._items.pop(key)
            self.history.append(dict(record, stale=True, staleReason='INVALIDATED'))
        for key in list(self.partials):
            if (snapshot_id is None or key[0] == snapshot_id) and (profile_id is None or key[1] == profile_id):
                self.history.append(dict(self.partials.pop(key), stale=True, staleReason='INVALIDATED'))
        return len(stale)

    def save_partial(self, task, partial):
        key = cache_key(task)
        if key not in self.partials and len(self.partials) >= self.max_entries:
            self.partials.pop(next(iter(self.partials)))
        self.partials[key] = deepcopy(partial)


def exclusion_candidate(model, result):
    """A bounded-unsat reachability result is only a candidate to exclude a requirement; never automatic."""
    if result.get('kind') != 'reachability' or result.get('status') != 'unsat':
        return None
    return dict(kind='requirement_exclusion_candidate', origin='model_unreachability', taskId=result.get('taskId'),
                scope=result.get('scope'), bound=result.get('bound'), inputDigest=result.get('inputDigest'),
                reviewState='pending', requiresHumanReview=True, excluded=False,
                note='Unreachable only within the finite model and bound; not a proof about the RTL or the spec.')


def _worker(kind, payload, queue):
    try:
        result = (bounded_solver.reach if kind == 'reach' else bounded_solver.solve)(payload)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        result = dict(taskId=payload.get('id'), status='error', scope='bounded', witness=None,
                      solverVersion=SOLVER_VERSION, inputDigest=_digest(payload),
                      diagnostics=[dict(code='WORKER_INPUT_ERROR', detail=str(exc))])
    queue.put(result)


def run_cancellable(kind, payload, cancel=None, hard_timeout_s=30.0, cache=None):
    """Run in a separate process; cancel() -> True (or the hard timeout) terminates it and stores a partial record."""
    if kind not in ('solve', 'reach'):
        raise ValueError('kind must be solve or reach')
    if kind == 'reach':
        gaps = _model_gaps(dict(payload, kind='reachability'), payload)
        if gaps:
            return dict(taskId=payload.get('id'), kind='reachability', status='unknown', scope='bounded',
                        solverVersion=SOLVER_VERSION, inputDigest=_digest(payload), witness=None,
                        assumptionStatus='unknown', diagnostics=gaps)
    context = multiprocessing.get_context('spawn')
    queue = context.Queue()
    proc = context.Process(target=_worker, args=(kind, payload, queue), daemon=True)
    started = time.monotonic()
    proc.start()
    result, reason = None, None
    while True:
        try:
            result = queue.get(timeout=0.05)
            break
        except queue_module.Empty:
            pass
        if cancel is not None and cancel():
            reason = 'canceled'
        elif time.monotonic() - started > hard_timeout_s:
            reason = 'timeout'
        elif not proc.is_alive() and queue.empty():
            reason = 'error'
        if reason:
            break
    if proc.is_alive():
        proc.terminate()
    proc.join(5)
    queue.close()
    queue.join_thread()
    elapsed = int((time.monotonic() - started) * 1000)
    if result is not None:
        return validate_witness(payload, result) if result.get('status') == 'sat' else result
    partial = dict(taskId=payload.get('id'), kind='reachability' if kind == 'reach' else payload.get('kind'),
                   status=reason, scope='bounded', solverVersion=SOLVER_VERSION, inputDigest=_digest(payload),
                   witness=None, elapsedMs=elapsed, partial=True, workerStopped=not proc.is_alive(),
                   diagnostics=[dict(code='WORKER_STOPPED', reason=reason)])
    if cache is not None and payload.get('snapshotId') and payload.get('profileId'):
        cache.save_partial(payload, partial)
    return partial


REACHABILITY_STATUS = {'sat': 'reachable_model', 'unsat': 'bounded_no_witness', 'unknown': 'unknown',
                       'timeout': 'timeout', 'error': 'error', 'unsupported': 'unsupported',
                       'canceled': 'not_run'}


def _domain_values(domain):
    if domain.get('type') == 'Bool':
        return [False, True]
    if domain.get('type') == 'Int':
        return list(range(domain['min'], domain['max'] + 1))
    return None


def _finite_closure(model, target_text, approved_exprs, bound):
    """Breadth-first fixed point over a fully enumerated Bool/Int model; None when it cannot be completed within bound."""
    states, inputs = model.get('states') or {}, model.get('inputs') or {}
    names, input_names = list(states), list(inputs)
    try:
        domains = [_domain_values(states[n]) for n in names] + [_domain_values(inputs[n]) for n in input_names]
    except (TypeError, KeyError):
        return None
    if any(d is None for d in domains) or not model.get('initial'):
        return None
    all_states = [dict(zip(names, c)) for c in itertools.product(*domains[:len(names)])]
    all_inputs = [dict(zip(input_names, c)) for c in itertools.product(*domains[len(names):])]
    if len(all_states) ** 2 * len(all_inputs) > 200000:
        return None
    rules = list(model.get('transition', [])) + list(approved_exprs)

    def typed(variables, values):
        return {n: dict(type=variables[n]['type'], value=v) for n, v in values.items()}

    initial = []
    for s in all_states:
        flags = [_holds(t, typed(states, s)) for t in model['initial']]
        if None in flags:
            return None
        if all(f is True for f in flags):
            initial.append(s)
    if not initial:
        return None
    key = lambda s: tuple(s[n] for n in names)
    seen = {key(s): 0 for s in initial}
    frontier, depth = initial, 0
    while frontier:
        following = []
        for s in frontier:
            for i in all_inputs:
                for n in all_states:
                    env = {**typed(states, s), **typed(inputs, i),
                           **{'next_' + k: v for k, v in typed(states, n).items()}}
                    flags = [_holds(t, env) for t in rules]
                    if None in flags:
                        return None
                    if all(f is True for f in flags) and key(n) not in seen:
                        seen[key(n)] = depth + 1
                        following.append(n)
        if not following:
            break
        if depth >= bound:
            return None
        depth += 1
        frontier = following
    hits = [_holds(target_text, typed(states, dict(zip(names, k)))) for k in seen]
    if None in hits:
        return None
    return dict(reached=any(hits), depth=depth, size=len(seen))


def _closure_of(task, exprs, models):
    model = models.get(task.get('transitionModelRef'))
    refs = task.get('queryExprRef')
    refs = refs if isinstance(refs, list) else [refs]
    target = exprs.get(refs[0]) if len(refs) == 1 and isinstance(refs[0], str) else None
    approved = [exprs.get(a.get('exprRef')) for a in task.get('assumptions') or []
                if isinstance(a, dict) and a.get('reviewState') == 'approved']
    if not isinstance(model, dict) or not isinstance(target, str) or None in approved:
        return None
    return _finite_closure(normalize_transition_model(model)[0], target, approved, task['bound'])


def run_reachability(task, exprs, models, cancel=None):
    """EXT-128 candidate view (additive): ReachabilityResult built from run_task.

    unsat is reported as bounded_no_witness. Only a completed finite closure that never hits the target is
    reported as unreachable_proven_scoped; it stays scoped to this model and is never an exclusion
    (exclusionAllowed is always False). Assumptions are attributed to their source anchors, split into used
    (approved) and unused.
    """
    if not isinstance(task, dict) or task.get('kind') != 'reachability':
        return dict(taskRef=task.get('id') if isinstance(task, dict) else None, status='error',
                    diagnostics=[dict(code='NOT_A_REACHABILITY_TASK')], closureComplete=False,
                    exclusionAllowed=False)
    raw = run_task(task, exprs, models, cancel)
    status = REACHABILITY_STATUS[raw['status']]
    witness = raw['witness']
    explored = None
    if status == 'reachable_model':
        explored = max(w['time'] for w in witness)
    elif status == 'bounded_no_witness':
        explored = task['bound']
    closure = None
    if status == 'bounded_no_witness':
        closure = _closure_of(task, exprs, models)
        if closure is not None and not closure['reached']:
            status, explored = 'unreachable_proven_scoped', closure['depth']
    assumptions = [dict(id=a.get('id'), sourceAnchorRefs=a.get('sourceAnchorRefs'),
                        reviewState=a.get('reviewState'), used=a.get('reviewState') == 'approved')
                   for a in task.get('assumptions') or [] if isinstance(a, dict)]
    limitations = []
    if status == 'unreachable_proven_scoped':
        limitations.append('finite closure of this model is complete and misses the target; scoped to this model, '
                           'its approved assumptions and the bound; not a proof about RTL or the full spec')
    if status in ('reachable_model', 'bounded_no_witness'):
        limitations.append('finite model only; no unbounded proof, no independent proof check')
    if status == 'bounded_no_witness':
        limitations.append(f'no target state within {task["bound"]} steps; says nothing beyond that bound')
    if any(not a['used'] for a in assumptions):
        limitations.append('unapproved assumptions were not applied')
    refs = task.get('boundSourceAnchorRefs')
    bound_refs = [r for r in refs if isinstance(r, str) and r.strip()] if isinstance(refs, list) else []
    if not bound_refs:
        limitations.append('bound has no source anchor; its basis in the source text is unattributed')
    return dict(taskRef=raw['taskId'], status=status, assumptionStatus=raw['assumptionStatus'],
                reproduction=raw['reproduction'],
                transitionModelRef=task.get('transitionModelRef'),queryExprRef=task.get('queryExprRef'),
                bound=task.get('bound'), boundSourceAnchorRefs=bound_refs,
                boundAttribution='anchored' if bound_refs else 'unattributed',
                exploredDepth=explored, closureComplete=status == 'unreachable_proven_scoped',
                witness=witness, assumptions=assumptions, limitations=limitations,
                diagnostics=raw['diagnostics'], inputDigest=raw['inputDigest'],
                solverVersion=raw['solverVersion'], independentlyChecked=False, exclusionAllowed=False)
