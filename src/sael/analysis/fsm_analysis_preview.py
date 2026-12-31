"""Read-only docs/41 §9.2 bridge from §9.1 candidates to Core and §91.

Guard bindings and signal domains must be supplied from the specification.
No RTL, approval, persistence or inferred priority is involved.
"""
import re

from sael.core.fsm_contract import analyze_fsm, evaluate_transition
from sael.source.model_loader import check_fsm_candidates
from sael.analysis.bounded_solver import solve


def _solver_domains(signals):
    """Translate only homogeneous finite Boolean/integer domains."""
    if not isinstance(signals, dict) or not signals:
        return None
    variables, domain = {}, []
    for name, values in signals.items():
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name)
                or name.lower() in ('true', 'false', 'and', 'or', 'not')
                or not isinstance(values, list) or not values):
            return None
        kind = type(values[0])
        if kind not in (bool, int) or any(type(v) is not kind for v in values) or len(set(values)) != len(values):
            return None
        if kind is bool:
            variables[name] = dict(type='Bool')
        else:
            variables[name] = dict(type='Int', min=min(values), max=max(values))
        literals = [str(v).lower() for v in values]
        domain.append('(' + ' || '.join(f'({name} == {v})' for v in literals) + ')')
    return variables, domain


def _predicate(guard, signals):
    if not isinstance(guard, dict):
        return None
    terms = []
    for name, value in guard.items():
        if name not in signals or not any(type(value) is type(v) and value == v for v in signals[name]):
            return None
        terms.append(f'({name} == {str(value).lower()})')
    return ' && '.join(terms) or 'true'


def preview_fsm(records, fsm_id, *, snapshot_id, profile_id, signals=None, guard_bindings=None,
                priority_rule=None, hold_policy=None, hold_anchors=None, effects=None, max_assignments=4096,
                transition_cases=None, anchor_ids=None):
    """Analyze one candidate FSM. Bindings map guard IDs to conjunctions of signal values.

    Priority order, hold anchors and per-transition output/resource effects are explicit
    specification inputs. Results are candidates and solver results remain bounded.
    """
    if not snapshot_id or not profile_id:
        return dict(status='unknown', reason='scope_undefined')
    summary, diagnostics = check_fsm_candidates(records, anchor_ids=anchor_ids)
    if diagnostics:
        return dict(status='blocked', diagnostics=diagnostics)
    by_id = {r['id']: r for r in records}
    fsm = by_id.get(fsm_id)
    if not fsm or fsm['kind'] != 'Fsm':
        return dict(status='blocked', reason='fsm_not_found')
    if (fsm['snapshotId'], fsm['profileId']) != (snapshot_id, profile_id):
        return dict(status='stale', reason='scope_mismatch')
    if any(r['instancePath'] != fsm['instancePath'] for r in records):
        return dict(status='blocked', reason='instance_scope_mismatch')
    states = [by_id[r] for r in fsm['stateRefs']]
    moves = [by_id[r] for r in fsm['transitionRefs']]
    widths = {s['encoding']['width'] for s in states if s['encoding']['status'] == 'defined'}
    width = next(iter(widths)) if len(widths) == 1 and all(s['encoding']['status'] == 'defined' for s in states) else None
    bindings = guard_bindings or {}
    neutral = dict(snapshotId=snapshot_id, profileId=profile_id, stateWidth=width,
                   states=[dict(id=s['id'], encoding=int(s['encoding']['value']) if s['encoding']['status'] == 'defined'
                                else None) for s in states],
                   resetRule=dict(initial=summary[fsm_id]['initialState']), signals=signals,
                   transitions=[], priorityRule=priority_rule, holdPolicy=hold_policy,
                   holdPolicyAnchors=hold_anchors)
    policy = fsm['illegalStatePolicy']
    if policy.get('status') == 'defined' and policy.get('action') == 'recover_to_state':
        neutral['illegalStatePolicy'] = dict(recoverTo=policy.get('stateRef'), anchors=policy.get('anchors'))
    for move in moves:
        ref = move['guardRef']
        guard = bindings.get(ref) if isinstance(ref, str) else None
        supplied = (effects or {}).get(move['id'], {})
        neutral['transitions'].append(dict(id=move['id'], **{'from': move['fromRef']}, to=move['toRef'],
                                           guard=guard, sourceAnchors=move['sourceAnchors'],
                                           actions=move['actions'], outputs=supplied.get('output'),
                                           resources=supplied.get('resource')))
    analysis = analyze_fsm(neutral, snapshot_id, profile_id)
    # Keep outputs and resources independent. An unclassified action list is not
    # evidence for either channel.
    channels = []
    for move in moves:
        supplied = (effects or {}).get(move['id'], {})
        for channel, expected in (('state', move['toRef']), ('output', supplied.get('output')),
                                  ('resource', supplied.get('resource'))):
            channels.append(dict(transition=move['id'], channel=channel, expected=expected,
                                 status='unknown' if expected is None else 'stated',
                                 sourceAnchorRefs=sorted(move['sourceAnchors'])))
    domains = _solver_domains(signals)
    queries = []
    for state, entries in analysis['guardPayloads'].items():
        predicates = [_predicate(e['guard'], signals) for e in entries] if domains else []
        if not domains or any(p is None for p in predicates):
            queries.append(dict(state=state, status='unknown', reason='guard_or_domain_undefined'))
            continue
        variables, domain = domains
        for kind in (('overlap', 'gap') if len(predicates) >= 2 else ('gap',)):
            task = dict(id=f'{fsm_id}:{state}:{kind}', kind=kind, variables=variables,
                        domain=domain, queries=predicates, maxAssignments=max_assignments)
            queries.append(dict(state=state, kind=kind, transitions=[e['transition'] for e in entries],
                                result=solve(task)))
    if transition_cases is not None and not isinstance(transition_cases, list):
        raise ValueError('transition_cases must be a list')
    evaluations = []
    for case in transition_cases or []:
        if not isinstance(case, dict):
            raise ValueError('transition case must be an object')
        if (case.get('snapshotId', snapshot_id), case.get('profileId', profile_id)) != (snapshot_id, profile_id):
            evaluations.append(dict(id=case.get('id'), status='stale', reason='scope_mismatch'))
            continue
        evaluations.append(dict(id=case.get('id'), **evaluate_transition(neutral, case.get('state'), case.get('signals'))))
    return dict(status='candidate', fsmId=fsm_id, snapshotId=snapshot_id, profileId=profile_id,
                instancePath=list(fsm['instancePath']), anchorIdsResolved=anchor_ids is not None,
                analysis=analysis, guardQueries=queries, expectations=channels,
                transitionEvaluations=evaluations, reviewState='candidate', behaviorVerified=False)
