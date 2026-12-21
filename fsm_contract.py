"""Layout-independent FSM view synchronisation (docs/41 sec 9.4, 41-AT-04/05).

Judgement lives here (Core); a viewer only renders the result. The table cell (state x event),
diagram edge, RTL case/if and SVA are all keyed by the same transition id. Where a view has no
sourced link the answer is `unknown` (never a guess). Layout hints (order, x/y) never reach the
semantic digest. Formal types/API are still pending contract review; this is a candidate shape.
"""
from hashlib import sha256
import json

VIEWS = ('table', 'diagram', 'rtl_case', 'rtl_if', 'sva')
LAYOUT_KEYS = ('order', 'x', 'y', 'position', 'layout')


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def build_sync_model(fsm, links, snapshot, profile):
    _need(isinstance(fsm, dict) and isinstance(fsm.get('transitions'), list), 'FSM needs a transitions list')
    _need(isinstance(snapshot, str) and snapshot and isinstance(profile, str) and profile, 'snapshot and profile are required')
    moves = {}
    for move in fsm['transitions']:
        _need(isinstance(move, dict) and all(isinstance(move.get(k), str) for k in ('id', 'from', 'event', 'to')),
              'Each transition needs string id, from, event and to')
        _need(move['id'] not in moves, 'Duplicate transition id: ' + move['id'])
        moves[move['id']] = move
    seen, by_move = set(), {t: {v: [] for v in VIEWS} for t in moves}
    for link in links:
        _need(isinstance(link, dict) and link.get('view') in VIEWS, 'Unknown view in link')
        _need(link.get('transitionId') in moves, 'Link refers to an unknown transition: %s' % link.get('transitionId'))
        _need(isinstance(link.get('id'), str) and link['id'] not in seen, 'Link ids must be unique strings')
        seen.add(link['id'])
        by_move[link['transitionId']][link['view']].append(
            dict(id=link['id'], anchors=sorted(link.get('anchors') or [])))
    items = {}
    for tid, move in moves.items():
        views = {v: (sorted(by_move[tid][v], key=lambda l: l['id']) or None) for v in VIEWS}
        items[tid] = dict(id=tid, state=move['from'], event=move['event'], to=move['to'],
                          cell=[move['from'], move['event']], views=views,
                          missing=[v for v in VIEWS if views[v] is None])
    semantic = dict(snapshot=snapshot, profile=profile, transitions=items)
    return dict(snapshot=snapshot, profile=profile, transitions=items, semanticDigest=_digest(semantic),
                layout={k: fsm.get(k) for k in LAYOUT_KEYS if k in fsm})


def select(model, transition_id=None, view=None, link_id=None):
    """Resolve one selection to the targets in every view. Missing evidence is reported as unknown."""
    if link_id is not None:
        for tid, item in model['transitions'].items():
            if any(l['id'] == link_id for ls in item['views'].values() for l in ls or []):
                transition_id = tid
                break
        else:
            raise ValueError('Unknown link id: %s' % link_id)
    _need(transition_id in model['transitions'], 'Unknown transition id: %s' % transition_id)
    item = model['transitions'][transition_id]
    targets = {v: (item['views'][v] if item['views'][v] is not None else dict(status='unknown', reason='no sourced link'))
               for v in VIEWS}
    return dict(transitionId=transition_id, cell=item['cell'], origin=view, targets=targets,
                snapshot=model['snapshot'], profile=model['profile'])


def evidence_status(model, evidence):
    """Old evidence is never reported as current: snapshot or profile mismatch gives `stale`."""
    if not isinstance(evidence, dict) or not evidence.get('snapshot') or not evidence.get('profile'):
        return 'unknown'
    if evidence['snapshot'] != model['snapshot'] or evidence['profile'] != model['profile']:
        return 'stale'
    return 'current'
