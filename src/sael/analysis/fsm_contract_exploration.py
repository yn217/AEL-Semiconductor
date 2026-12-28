"""FSM combination exploration targets (docs/41 §9.3, #322).

Expands a spec-side FSM description into candidate exploration targets: state x event x declared axes
(reset / free space / error), start x abort|reset, done x restart, and self-loops. Each target checks state,
output and resource retention as three separate aspects. Expectations come only from the spec-side input or
from fsm_memory_obligations; anything not stated is 'unknown'. Targets are candidates for the 33-35 plans and
are linked to 09 obligation ids; nothing here approves, executes or verifies a target. 'unexplored' (in scope,
not yet enumerated) and 'out_of_scope' (excluded WITH a source anchor) are kept apart; an exclusion without
an anchor stays 'unexplored'.
"""
from hashlib import sha256
from itertools import islice, product
import json
from math import prod

from fsm_contract import check_guards, guard_payloads
from fsm_memory_obligations import OBLIGATION, _digest, fsm_obligations

UNKNOWN = 'unknown'
AXES = ('reset', 'space', 'error', 'timing')
DEFAULT_LIMIT = 5000
# Output has no 09 obligation kind yet, so an output check unit has no obligation ref and is reported as a gap.
ASPECT_KINDS = dict(state=('fsm_transition', 'fsm_hold'), output=(), resource=('fsm_action', 'fsm_self_loop_action'))


def _id(*parts):
    seed = json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return 'FXT-' + sha256(seed.encode()).hexdigest()[:16].upper()


def _check_unit(name, aspect, linked):
    refs = sorted(o['id'] for o in linked if o['kind'] in ASPECT_KINDS[name])
    return dict(aspect=name, expected=aspect['expected'], basis=aspect['basis'], obligationRefs=refs,
                gap=None if refs else 'no_09_obligation_for_aspect')


def _names(fsm, key, known):
    value = fsm.get('roles', {}).get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError('roles.%s must be a list of names' % key)
    if any(v not in known for v in value):
        raise ValueError('roles.%s refers to an unknown name' % key)
    return value


def _exclusions(fsm):
    out = {}
    for item in fsm.get('outOfScope', []):
        if not isinstance(item, dict) or not isinstance(item.get('target'), str) or not isinstance(item.get('reason'), str):
            raise ValueError('Malformed outOfScope entry')
        if item.get('anchors'):
            out[item['target']] = item
    return out


def explore_fsm(fsm, limit=DEFAULT_LIMIT):
    if type(limit) is not int or limit < 1:
        raise ValueError('Invalid limit')
    obligations = fsm_obligations(fsm)          # validates the input
    digest = _digest(fsm)
    hold = fsm.get('holdPolicy')
    states = [s['id'] for s in fsm.get('states', [])]
    events = list(fsm.get('events', []))
    axes = fsm.get('axes', {})
    if not isinstance(axes, dict) or set(axes) - set(AXES):
        raise ValueError('Unknown axis')
    for values in axes.values():
        if not isinstance(values, list) or len(values) < 2 or not all(isinstance(v, str) for v in values) \
                or len(set(values)) != len(values):
            raise ValueError('An axis needs two or more distinct string values')
    starts = _names(fsm, 'start', events)
    reset_names = _names(fsm, 'reset', events)
    aborts = _names(fsm, 'abort', events) + [e for e in reset_names if e not in _names(fsm, 'abort', events)]
    done = _names(fsm, 'done', states)
    excluded = _exclusions(fsm)
    moves = {}
    for move in fsm.get('transitions', []):
        moves.setdefault((move['from'], move['event']), []).append(move)
    by_pair, by_concurrent = {}, {}
    for ob in obligations:
        scope = ob['scope']
        if 'event' in scope:
            by_pair.setdefault((scope['state'], scope['event']), []).append(ob)
        elif 'events' in scope:
            by_concurrent.setdefault((scope['state'], frozenset(scope['events'])), []).append(ob)

    def aspects(state, event_list):
        found = moves.get((state, event_list[0]), []) if len(event_list) == 1 else []
        single = found[0] if len(found) == 1 else None
        # An explicit guard adds a condition beyond the event. Without a
        # binding for that condition, a unique transition need not fire.
        if single is not None and 'guard' in single and single['guard'] != {}:
            single = None
        # A transition without a source anchor has no spec basis for its expectations.
        if single is not None and not single.get('sourceAnchors'):
            single = None
        # A hold rule without a source anchor is not a spec basis for keeping the state.
        held = not found and len(event_list) == 1 and hold == 'implicit_hold' and bool(fsm.get('policyAnchors'))
        result = {}
        for name, key in (('state', 'to'), ('output', 'outputs'), ('resource', 'resources')):
            if single is not None and not axes and key in single:
                value = single[key]
            elif single is not None and not axes and key == 'resources' and single.get('actions') is not None:
                value = single['actions']
            elif name == 'state' and held and not axes:
                value = state
            else:
                value = UNKNOWN
            result[name] = dict(expected=value, basis='spec' if value != UNKNOWN else 'not_stated')
        return result

    targets = []

    def add(kind, scope, event_list, linked, axis_values=None):
        label = kind + ':' + json.dumps(scope, sort_keys=True, ensure_ascii=False)
        ref = excluded.get(label) or excluded.get(kind)
        obligations_linked = [o for o in linked if o['group'] == OBLIGATION]
        expected = aspects(scope['state'], event_list)
        record = dict(id=_id(kind, scope, axis_values), kind=kind, scope=scope, axisValues=axis_values or {},
                      status='out_of_scope' if ref else 'unexplored', aspects=expected,
                      checkUnits=[_check_unit(name, expected[name], obligations_linked) for name in ASPECT_KINDS],
                      obligationRefs=sorted(o['id'] for o in obligations_linked),
                      gapRefs=sorted(o['id'] for o in linked if o['group'] != OBLIGATION),
                      sourceAnchors=sorted({a for e in event_list for m in moves.get((scope['state'], e), [])
                                            for a in m.get('sourceAnchors', [])}),
                      instanceScope=fsm.get('instanceScope'),
                      reviewState='candidate', generated=True, registerTo=['33', '34', '35'], coverageRef='09',
                      profileId=fsm.get('profileId'), snapshotId=fsm.get('snapshotId'), specDigest=digest)
        if ref:
            record['exclusion'] = dict(reason=ref['reason'], anchors=sorted(ref['anchors']))
        elif not obligations_linked:
            record['gap'] = 'no_09_obligation_mapped'
        targets.append(record)

    names = [a for a in AXES if a in axes]
    total = len(states) * len(events) * prod(len(axes[a]) for a in names)
    count = 0
    for state in states:
        for event in events:
            for combo in islice(product(*(axes[a] for a in names)), max(0, limit - count)):
                count += 1
                add('state_event', dict(state=state, event=event), [event], by_pair.get((state, event), []),
                    dict(zip(names, combo)))
    for state in states:
        for start in starts:
            for stop in aborts:
                add('start_x_abort_reset', dict(state=state, events=[start, stop]), [start, stop],
                    by_concurrent.get((state, frozenset([start, stop])), []))
    for state in done:
        for start in starts:
            add('done_x_restart', dict(state=state, event=start), [start], by_pair.get((state, start), []))
    for (state, event), group in sorted(moves.items()):
        for move in group:
            if move['to'] == state:
                add('self_loop', dict(state=state, event=event, transition=move['id']), [event],
                    [o for o in by_pair.get((state, event), []) if o['scope'].get('transition') == move['id']])
    targets.sort(key=lambda t: t['id'])
    roles = fsm.get('roles', {})
    return dict(
        targets=targets,
        guardPayloads=guard_payloads(fsm),
        guardDiagnostics=check_guards(fsm),
        axesDeclared=names,
        axesNotDeclared=[dict(axis=a, status='unexplored', reason='axis_not_declared_in_spec') for a in AXES if a not in axes],
        roleGaps=[dict(role=r, status='unexplored', reason='role_not_declared') for r in ('start', 'abort', 'done')
                  if not roles.get(r)],
        stateEventTotal=total, stateEventTruncated=max(0, total - limit),
        counts={s: sum(1 for t in targets if t['status'] == s) for s in ('unexplored', 'out_of_scope')},
        note='candidates only; unexplored and out_of_scope are separate; unknown is not a pass')
