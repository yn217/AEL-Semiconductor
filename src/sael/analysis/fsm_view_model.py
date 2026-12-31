"""FSMView data contract (docs/73 6.1): semantic FSM model and separately stored FsmLayout.

The semantic model is normalized from a 41-chapter FSM/Transition input. Anything the input does not
state stays None (unknown) and is reported as a diagnostic; no default transition, priority or initial
state is ever inferred. Layout changes never affect the semantic digest.
"""
from hashlib import sha256
from collections import Counter
import json
import math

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
        guard = _opt_str(t.get('guard'), 'guard')
        moves.append({'id': t['id'], 'from': t['from'], 'to': t['to'], 'event': _opt_str(t.get('event'), 'event'),
                      'guard': guard if guard and guard.strip() else None,
                      'guardRef': _opt_str(t.get('guardRef'), 'guardRef'),
                      'guardEvidenceRefs': _refs(t.get('guardEvidenceRefs'), 'guardEvidenceRefs'),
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
        if len(group) > 1:
            priorities = Counter(t['priority'] for t in group)
            unordered = [t['id'] for t in group
                         if t['priority'] is None or priorities[t['priority']] > 1]
            if unordered:
                out.append(dict(kind='priority-missing', refs=sorted(unordered)))
    if model['states']:
        out.append(dict(kind='reachability-undetermined', refs=[]))
    return out


def semantic_digest(model):
    text = json.dumps(model, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return sha256(text.encode()).hexdigest()


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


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
    def point(p):
        return ((isinstance(p, (list, tuple)) and len(p) == 2 and all(_num(v) for v in p))
                or (isinstance(p, dict) and all(_num(p.get(k)) for k in ('x', 'y'))))
    _need(all(point(p) for route in layout['edgeRoutes'].values() for p in route),
          'edge route points must have finite x and y')
    vp = layout['viewport']
    _need(isinstance(vp, dict) and all(_num(vp.get(k)) for k in ('x', 'y', 'zoom')) and vp['zoom'] > 0,
          'viewport needs numeric x, y and positive zoom')
    if model is not None:
        _need(layout['fsmRef'] == model['id'], 'layout fsmRef does not match the FSM (stale layout)')
        _need(set(layout['nodePositions']) <= {s['id'] for s in model['states']}, 'nodePositions refer to unknown state')
        _need(set(layout['edgeRoutes']) <= {t['id'] for t in model['transitions']}, 'edgeRoutes refer to unknown transition')
    return layout


def _defined(value, key):
    return value[key] if isinstance(value, dict) and value.get('status') == 'defined' else None



def diagnostic_summary(model):
    """Expose each established diagnostic without inferring guard satisfiability or reachability."""
    rows = diagnostics(model)
    mapping = {"initial-undefined": "initial-undefined", "initial-ambiguous": "initial-ambiguous",
               "guard-duplicate": "guard-duplicate", "guard-unknown": "guard-unknown",
               "priority-missing": "priority-missing", "dangling-state": "dangling-state"}
    summary = {}
    for row in rows:
        kind = mapping.get(row["kind"])
        if kind:
            item = summary.setdefault(kind, dict(state="issue", refs=[]))
            item["refs"] = sorted(set(item["refs"] + row["refs"]))
    if "initial-undefined" not in summary and "initial-ambiguous" not in summary:
        summary["initial-undefined"] = dict(state="ok", refs=[])
    if "priority-missing" not in summary:
        outgoing = Counter(t["from"] for t in model["transitions"])
        branching = any(outgoing[s["id"]] > 1 for s in model["states"])
        summary["priority-missing"] = dict(state="unknown" if branching else "ok", refs=[])
    return summary


def preview_draft(fsm):
    """Validate an isolated editor draft and return Core diagnostics without changing records."""
    if not isinstance(fsm, dict):
        raise ValueError("FSM draft must be an object")
    model = normalize_fsm(fsm)
    return dict(semanticDigest=semantic_digest(model), diagnostics=diagnostics(model),
                coreDiagnostics=diagnostic_summary(model))

def _fsm_entry(fsm, by_id):
    """Editor-shaped FSM from candidate records. Anything not stated stays None; nothing is inferred."""
    reset = _defined(fsm.get('resetRule'), 'stateRef')
    states, moves = [], []
    for key, kind in (('stateRefs', 'State'), ('transitionRefs', 'Transition')):
        refs = fsm.get(key) or []
        _need(isinstance(refs, list) and all(isinstance(r, str) and r for r in refs), key + ' must be a list of IDs')
        _need(len(set(refs)) == len(refs), key + ' contains duplicate IDs')
        _need(all(r in by_id and by_id[r].get('kind') == kind for r in refs), key + ' contains unresolved IDs')
    for sid in fsm.get('stateRefs') or []:
        s = by_id.get(sid)
        if s and s.get('kind') == 'State':
            enc = s.get('encoding')
            states.append(dict(id=sid, label=s.get('label'), initial=True if sid == reset else None,
                               code=_defined(enc, 'value'),
                               evidenceRefs=s.get('sourceAnchors')))
    for tid in fsm.get('transitionRefs') or []:
        t = by_id.get(tid)
        if t and t.get('kind') == 'Transition':
            guard = t.get('guardRef')
            guard_record = by_id.get(guard) if isinstance(guard, str) else None
            guard_label = (guard_record.get('label') if guard_record and guard_record.get('kind') == 'Guard' else None)
            actions = t.get('actions')
            timing = _defined(t.get('timing'), 'kind')
            priority_anchors = t.get('priorityAnchors')
            priority = _defined(t.get('priority'), 'value') if isinstance(priority_anchors, list) and priority_anchors else None
            event = t.get('event')
            moves.append({'id': tid, 'from': t.get('fromRef'), 'to': t.get('toRef'),
                          'event': event if isinstance(event, str) and event else None,
                          'guard': guard_label if isinstance(guard_label, str) else None,
                          'guardRef': guard if isinstance(guard, str) else None,
                          'guardEvidenceRefs': guard_record.get('sourceAnchors') if guard_record and guard_record.get('kind') == 'Guard' else [],
                          'action': ', '.join(actions) if isinstance(actions, list) and actions else None,
                          'timing': timing,
                          'priority': priority, 'evidenceRefs': t.get('sourceAnchors')})
    model = normalize_fsm(dict(id=fsm['id'], states=states, transitions=moves))
    diags = diagnostics(model)
    core = diagnostic_summary(model)
    editor = dict(id=model['id'],
                  states=[dict(s, anchors=s['evidenceRefs'], encoding=s['code']) for s in model['states']],
                  transitions=[dict(t, anchors=t['evidenceRefs']) for t in model['transitions']])
    return dict(id=fsm['id'], status='ok', semanticDigest=semantic_digest(model), fsm=editor,
                diagnostics=diags, coreDiagnostics=core)


def read_view(snapshot_id, profile_id, records):
    """Version-pinned read payload. Other snapshot/profile records are excluded and counted, never merged."""
    kept = [r for r in records if isinstance(r, dict) and r.get('snapshotId') == snapshot_id
            and r.get('profileId') == profile_id]
    base = dict(snapshotId=snapshot_id, profileId=profile_id, excluded=len(records) - len(kept))
    by_id, duplicates = {}, set()
    for r in kept:
        rid = r.get('id')
        if isinstance(rid, str):
            if rid in by_id:
                duplicates.add(rid)
            by_id[rid] = r
    for rid in duplicates:
        del by_id[rid]
    fsms = []
    for rec in sorted((r for r in kept if r.get('kind') == 'Fsm'), key=lambda r: str(r.get('id'))):
        try:
            _need(rec.get('id') in by_id, 'FSM ID is missing or duplicated')
            fsms.append(_fsm_entry(rec, by_id))
        except (ValueError, AttributeError, TypeError) as error:
            fsms.append(dict(id=rec.get('id'), status='invalid', reason=str(error)[:200], fsm=None,
                             diagnostics=[], coreDiagnostics={}))
    if not fsms:
        return dict(base, status='unknown', reason='no FSM records for this snapshot/profile', fsms=[])
    return dict(base, status='ok', fsms=fsms)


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
