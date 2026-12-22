"""SolverTask / SolverResult contract over bounded_solver (docs/91 §8.2, review draft).

Not a formal schema. Refs are resolved through caller-supplied tables; the engine is the finite-domain
enumerator in bounded_solver, so unbounded proofs are never reported and no proof artifact is produced.
"""
import time

import bounded_solver

KINDS = ('satisfiability', 'overlap', 'gap', 'equivalence', 'inclusion', 'reachability', 'invariant_bounded')
STATUSES = ('sat', 'unsat', 'unknown', 'timeout', 'error', 'canceled', 'unsupported')
SCOPES = ('condition_only', 'bounded', 'unbounded')
ASSUMPTION_STATUSES = ('consistent', 'inconsistent', 'unknown')
REQUIRED = ('id', 'kind', 'snapshotId', 'profileId', 'modelDigest', 'queryExprRef',
            'timeoutMs', 'resourceLimit', 'adapterVersion')
ASSUMPTION_FIELDS = ('id', 'exprRef', 'origin', 'sourceAnchorRefs', 'reviewState')
ENGINE_KINDS = ('satisfiability', 'overlap', 'gap', 'equivalence', 'inclusion')


def validate_task(task):
    """Return a list of problem strings; empty means the task is well formed."""
    if not isinstance(task, dict):
        return ['task must be an object']
    problems = [f'missing {k}' for k in REQUIRED if task.get(k) in (None, '', [])]
    if task.get('kind') is not None and task['kind'] not in KINDS:
        problems.append('unknown kind')
    if not isinstance(task.get('assumptions'), list):
        problems.append('assumptions must be a list')
    else:
        for i, a in enumerate(task['assumptions']):
            if not isinstance(a, dict):
                problems.append(f'assumption {i} must be an object')
                continue
            problems += [f'assumption {i} missing {k}' for k in ASSUMPTION_FIELDS
                         if a.get(k) is None or (a[k] == '' or (a[k] == [] and k != 'sourceAnchorRefs'))]
    for key in ('timeoutMs', 'resourceLimit'):
        if key in task and (type(task[key]) is not int or task[key] <= 0):
            problems.append(f'{key} must be a positive integer')
    if task.get('kind') in ('reachability', 'invariant_bounded'):
        if not task.get('transitionModelRef'):
            problems.append('transitionModelRef required')
        if type(task.get('bound')) is not int or task['bound'] < 0:
            problems.append('bound required')
    return problems


def _result(task, status, scope='bounded', assumption_status='unknown', witness=None, diagnostics=None,
            started=None, digest=None, version=None):
    if scope not in SCOPES or scope == 'unbounded':
        scope = 'bounded'  # the initial M3 provides no unbounded proof
    task_id = task.get('id') if isinstance(task, dict) else None
    elapsed = int((time.monotonic() - started) * 1000) if started else 0
    return dict(taskId=task_id, status=status, scope=scope, assumptionStatus=assumption_status,
                witness=witness, proofArtifactRef=None, diagnostics=diagnostics or [], elapsedMs=elapsed,
                inputDigest=digest or '', solverVersion=version or bounded_solver.SOLVER_VERSION,
                independentlyChecked=False,  # solver report only: no proof artifact was checked
                lane='solver', executionEvidence=False)  # witnesses are never RTL simulation evidence (SOL-D09)


def _witness(raw, variables):
    return [dict(variableId=n, type=(variables.get(n) or {}).get('type'), value=v, time=0)
            for n, v in sorted(raw.items())]


def run_task(task, exprs, models, cancel=None):
    """exprs: {exprRef: expression text}; models: {key: dict(variables, domain?)} looked up by modelDigest,
    or a reachability model (states, inputs?, initial, transition) by transitionModelRef.
    An unresolved ref yields unknown, never a guess."""
    started = time.monotonic()
    problems = validate_task(task)
    if problems:
        return _result(task, 'error', started=started, diagnostics=[dict(code='INVALID_TASK', detail=problems)])
    digest = bounded_solver._digest(task)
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
    missing = [r for r in refs if r not in exprs] + ([] if model else [model_key])
    if missing:
        return _result(task, 'unknown', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='UNRESOLVED_REF', ref=m) for m in missing])
    limits = dict(timeoutMs=task['timeoutMs'], maxAssignments=task['resourceLimit'])
    try:
        if kind == 'reachability':
            raw = bounded_solver.reach(dict(model, id=task['id'], bound=task['bound'], target=exprs[refs[0]],
                                            assumptions=approved, **limits))
            path = raw.get('witness')
            witness = [dict(variableId=n, type=(model['states'].get(n) or {}).get('type'), value=v, time=t)
                       for t, state in enumerate(path or []) for n, v in sorted(state.items())] or None
        else:
            raw = bounded_solver.solve(dict(id=task['id'], kind=kind, variables=model['variables'],
                                            domain=model.get('domain', []), assumptions=approved,
                                            queries=[exprs[r] for r in refs], **limits))
            witness = _witness(raw['witness'], model['variables']) if raw.get('witness') else None
    except (ValueError, KeyError) as error:
        return _result(task, 'error', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='ENGINE_REFUSED', detail=str(error))])
    if raw['status'] == 'sat' and not witness:
        return _result(task, 'error', started=started, digest=digest,
                       diagnostics=diagnostics + [dict(code='WITNESS_MISSING')])
    return _result(task, raw['status'], raw.get('scope', 'bounded'), raw.get('assumptionStatus', 'unknown'),
                   witness, diagnostics + list(raw.get('diagnostics', [])), started, digest,
                   raw.get('solverVersion'))
