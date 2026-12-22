"""FSMView data contract (docs/73 6.1): semantic FSM model and separately stored FsmLayout.

The semantic model is normalized from a 41-chapter FSM/Transition input. Anything the input does not
state stays None (unknown) and is reported as a diagnostic; no default transition, priority or initial
state is ever inferred. Layout changes never affect the semantic digest.
"""
from hashlib import sha256
import json

VIEW_MODES = ('diagram', 'table', 'source')
LAYOUT_KEYS = ('fsmRef', 'layoutRevision', 'nodePositions', 'edgeRoutes', 'viewport')


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _opt_str(value, name):
    _need(value is None or isinstance(value, str), name + ' must be a string or null')
    return value


def _refs(value, name):
    value = [] if value is None else value
    _need(isinstance(value, list) and all(isinstance(v, str) for v in value), name + ' must be a list of strings')
    return sorted(set(value))


def _flag(value, name):
    _need(value is None or isinstance(value, bool), name + ' must be a boolean or null')
    return value


def normalize_fsm(fsm):
    _need(isinstance(fsm, dict) and isinstance(fsm.get('id'), str) and fsm['id'], 'FSM needs a string id')
    raw_states, raw_moves = fsm.get('states', []), fsm.get('transitions', [])
    _need(isinstance(raw_states, list) and isinstance(raw_moves, list), 'states and transitions must be lists')
    states, moves = [], []
    for s in raw_states:
        _need(isinstance(s, dict) and isinstance(s.get('id'), str) and s['id'], 'Each state needs a string id')
        states.append(dict(id=s['id'], label=_opt_str(s.get('label'), 'label'), code=_opt_str(s.get('code'), 'code'),
                           initial=_flag(s.get('initial'), 'initial'), terminal=_flag(s.get('terminal'), 'terminal'),
                           evidenceRefs=_refs(s.get('evidenceRefs'), 'evidenceRefs')))
    for t in raw_moves:
        _need(isinstance(t, dict) and all(isinstance(t.get(k), str) and t[k] for k in ('id', 'from', 'to')),
              'Each transition needs string id, from and to')
        priority = t.get('priority')
        _need(priority is None or (isinstance(priority, int) and not isinstance(priority, bool)), 'priority must be an integer or null')
        moves.append({'id': t['id'], 'from': t['from'], 'to': t['to'], 'guard': _opt_str(t.get('guard'), 'guard'),
                      'priority': priority, 'action': _opt_str(t.get('action'), 'action'),
                      'timing': _opt_str(t.get('timing'), 'timing'), 'evidenceRefs': _refs(t.get('evidenceRefs'), 'evidenceRefs')})
    for kind, items in (('state', states), ('transition', moves)):
        ids = [i['id'] for i in items]
        _need(len(ids) == len(set(ids)), 'Duplicate ' + kind + ' id')
    return dict(id=fsm['id'], states=states, transitions=moves)


def diagnostics(model):
    """Separate diagnostics; reachability is delegated to Core/solver and reported as undetermined."""
    out, known = [], {s['id'] for s in model['states']}
    initial = [s['id'] for s in model['states'] if s['initial']]
    if not initial:
        out.append(dict(kind='initial-undefined', refs=[]))
    elif len(initial) > 1:
        out.append(dict(kind='initial-ambiguous', refs=initial))
    by_source = {}
    for t in model['transitions']:
        for end in (t['from'], t['to']):
            if end not in known:
                out.append(dict(kind='dangling-state', refs=[t['id'], end]))
        if t['guard'] is None:
            out.append(dict(kind='guard-unknown', refs=[t['id']]))
        by_source.setdefault(t['from'], []).append(t)
    for _, group in sorted(by_source.items()):
        seen = {}
        for t in group:
            if t['guard'] is not None:
                seen.setdefault(t['guard'], []).append(t['id'])
        for ids in seen.values():
            if len(ids) > 1:
                out.append(dict(kind='guard-duplicate', refs=sorted(ids)))
        if len(group) > 1 and any(t['priority'] is None for t in group):
            out.append(dict(kind='priority-missing', refs=sorted(t['id'] for t in group if t['priority'] is None)))
    if model['states']:
        out.append(dict(kind='reachability-undetermined', refs=[]))
    return out


def semantic_digest(model):
    text = json.dumps(model, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return sha256(text.encode()).hexdigest()


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_layout(layout, model=None):
    _need(isinstance(layout, dict) and set(layout) == set(LAYOUT_KEYS), 'FsmLayout needs exactly ' + ','.join(LAYOUT_KEYS))
    _need(isinstance(layout['fsmRef'], str) and layout['fsmRef'], 'fsmRef must be a string')
    rev = layout['layoutRevision']
    _need(isinstance(rev, int) and not isinstance(rev, bool) and rev >= 0, 'layoutRevision must be a non-negative integer')
    _need(isinstance(layout['nodePositions'], dict) and all(
        isinstance(p, dict) and _num(p.get('x')) and _num(p.get('y')) for p in layout['nodePositions'].values()),
        'nodePositions must map ids to {x,y}')
    _need(isinstance(layout['edgeRoutes'], dict) and all(isinstance(r, list) for r in layout['edgeRoutes'].values()),
          'edgeRoutes must map ids to point lists')
    vp = layout['viewport']
    _need(isinstance(vp, dict) and all(_num(vp.get(k)) for k in ('x', 'y', 'zoom')) and vp['zoom'] > 0,
          'viewport needs numeric x, y and positive zoom')
    if model is not None:
        _need(layout['fsmRef'] == model['id'], 'layout fsmRef does not match the FSM (stale layout)')
        _need(set(layout['nodePositions']) <= {s['id'] for s in model['states']}, 'nodePositions refer to unknown state')
        _need(set(layout['edgeRoutes']) <= {t['id'] for t in model['transitions']}, 'edgeRoutes refer to unknown transition')
    return layout


def build_view(fsm, layout=None, mode='diagram'):
    _need(mode in VIEW_MODES, 'Unknown view mode')
    model = normalize_fsm(fsm)
    view = dict(mode=mode, fsm=model, semanticDigest=semantic_digest(model), diagnostics=diagnostics(model),
                layout=layout, layoutState='absent' if layout is None else 'ready')
    if layout is not None:
        try:
            validate_layout(layout, model)
        except ValueError as error:
            view.update(layout=None, layoutState='stale', layoutError=str(error))
    return view
