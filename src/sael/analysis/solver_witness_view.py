"""Validated, read-only projection of solver witnesses for docs/91 §8.5.

The caller supplies the resolved engine payload used for the result. A solver
trace is never simulation evidence. Malformed or invalid traces have no table.
"""

from . import solver_reachability as solver


def project_witness(payload, result):
    """Return a table or a diagnostic without modifying the result or model."""
    if result.get('status') != 'sat':
        return dict(status=result.get('status', 'unknown'), table=None, diagnostics=[])
    for key in ('snapshotId', 'profileId', 'solverVersion', 'inputDigest'):
        if key in payload and key in result and payload[key] != result[key]:
            return dict(status='stale', table=None, diagnostics=[dict(code='WITNESS_CONTEXT_MISMATCH', key=key)])
    if result.get('kind') and payload.get('kind') and result['kind'] != payload['kind']:
        return dict(status='error', table=None, diagnostics=[dict(code='WITNESS_KIND_MISMATCH')])
    rows = result.get('witness')
    try:
        if not isinstance(rows, list) or not rows:
            raise ValueError('typed witness rows required')
        temporal = payload.get('kind') == 'reachability' or 'target' in payload
        domains = {**(payload.get('inputs') or {}), **(payload.get('states') or {})} if temporal else payload['variables']
        frames = {}
        for row in rows:
            name, time, value = row['variableId'], row['time'], row['value']
            if type(time) is not int or time < 0 or (not temporal and time != 0):
                raise ValueError('invalid witness time')
            if name not in domains or row['type'] != domains[name].get('type'):
                raise ValueError('witness type or variable mismatch')
            frame = frames.setdefault(time, {})
            if name in frame:
                raise ValueError('duplicate witness variable at time')
            frame[name] = value
        if sorted(frames) != list(range(len(frames))):
            raise ValueError('witness times must start at zero and be contiguous')
        path = [frames[t] for t in range(len(frames))]
        checked = solver.validate_witness(payload, dict(result, kind=payload.get('kind'),
                                                       witness=path if temporal else path[0]))
        if checked['status'] != 'sat':
            return dict(status='error', table=None, diagnostics=checked.get('diagnostics', []))
        names = sorted({name for frame in path for name in frame})
        table = dict(lane=solver.LANE, origin='solver', simulated=False, evidence=False,
                     taskId=result.get('taskId'), snapshotId=result.get('snapshotId'),
                     profileId=result.get('profileId'), solverVersion=result.get('solverVersion'),
                     inputDigest=result.get('inputDigest'), scope=result.get('scope'),
                     columns=['time'] + names,
                     rows=[dict(time=t, **{name: frame.get(name) for name in names}) for t, frame in enumerate(path)])
        return dict(status='sat', table=table, diagnostics=[])
    except (KeyError, TypeError, ValueError) as exc:
        return dict(status='error', table=None, diagnostics=[dict(code='INVALID_WITNESS', detail=str(exc))])
