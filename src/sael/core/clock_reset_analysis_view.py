"""Snapshot-bound, specification-only clock/reset analysis for the viewer."""
from . import clock_reset_analysis_bridge, clock_reset_model
from . import clock_reset_domain


def declared_modes(snapshot, profile, records):
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    modes = set()
    for r in loaded['records']:
        if r['reviewState'] == 'rejected':
            continue
        values = r.get('modeRefs', []) if r['kind'] == 'ClockDomain' else [r.get('mode')] if r['kind'] == 'ClockRelation' else []
        modes.update(v for v in values if isinstance(v, str) and v.strip() and v != 'unknown' and len(v) <= 128)
    return sorted(modes)


def reset_scenario(records, mode, scenario):
    """Evaluate one hypothetical target, never treat supplied counts as RTL evidence."""
    if not isinstance(scenario, dict) or set(scenario) - {'reset', 'target', 'state', 'edges'}:
        return dict(status='unknown', reason='invalid_scenario')
    rid, target, state, edges = (scenario.get(k) for k in ('reset', 'target', 'state', 'edges'))
    if (not isinstance(rid, str) or not isinstance(target, str) or state not in ('stopped', 'running', 'unknown')
            or edges is not None and (type(edges) is not int or not 0 <= edges <= 10**9)
            or state == 'stopped' and edges not in (None, 0)):
        return dict(status='unknown', reason='invalid_scenario')
    reset = next((r for r in records if r['kind'] == 'ResetDomain' and r['id'] == rid), None)
    if not reset or target not in reset['targetClockRefs']:
        return dict(status='unknown', reason='reset_target_not_declared')
    clocks = [r for r in records if r['kind'] == 'ClockDomain' and r['clockRef'] == target and mode in r['modeRefs']]
    edge_values = {r['edge'] for r in clocks if isinstance(r['edge'], str)}
    edge = {'rising': 'posedge', 'falling': 'negedge', 'posedge': 'posedge', 'negedge': 'negedge'}.get(
        next(iter(edge_values)) if len(edge_values) == 1 else None)
    target_states = {target: dict(edge=edge, edgesSinceRelease=edges)} if edge and edges is not None else {}
    result = clock_reset_domain.check_reset_deassert(dict(syncStages=reset['syncStages'], targetClockRefs=[target],
        targetEdge=edge, targetClockStates=target_states))
    return dict(status='hypothetical', reset=rid, target=target, state=state, edges=edges, qualifyingEdge=edge,
                scope='selected_target_only', **result)


def read_analysis(snapshot, profile, records, mode, scenario=None):
    if mode not in declared_modes(snapshot, profile, records):
        return dict(snapshotId=snapshot, profileId=profile, status='unknown', reason='mode_not_declared')
    loaded = clock_reset_model.load_clock_reset_records(records, snapshot, profile)
    records = [r for r in loaded['records'] if r['reviewState'] != 'rejected']
    result = clock_reset_analysis_bridge.analyze_clock_reset_records(records, snapshot=snapshot, profile=profile, mode=mode)
    view = dict(result, snapshotId=snapshot, profileId=profile, declaredModes=declared_modes(snapshot, profile, records),
                inputLayer='specification_candidates', rtlEvidenceSupplied=False)
    if scenario is not None:
        view['scenario'] = reset_scenario(records, mode, scenario)
    return view
