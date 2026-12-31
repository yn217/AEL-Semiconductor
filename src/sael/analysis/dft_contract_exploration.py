"""Enumerate DFT / Scan / MBIST combination candidates (docs/49 §9.3) from a spec-side description.

Output items are review candidates for the 33-35 exploration plan; nothing is approved or verified here.
Status values are kept apart: `unknown` (the spec gives too little to form the combination), `unexplored`
(defined, no disposition yet), `explored` (a disposition with evidence refs for the current profile/snapshot),
`not_applicable` (a disposition with a reason and source anchors), `stale` (the disposition was recorded for another
profile or snapshot and is not counted). Nothing is inferred from RTL and no priority or rule is filled in.
"""
from hashlib import sha256
import json

FAMILIES = ('mode_entry_exit', 'scan_enable_clock_reset', 'mbist_start_functional', 'done_repair', 'fail_recovery')
UNKNOWN, UNEXPLORED, EXPLORED, NOT_APPLICABLE, STALE = 'unknown', 'unexplored', 'explored', 'not_applicable', 'stale'


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _present(value):
    if isinstance(value, dict) and 'status' in value:
        return value['status'] == 'defined' and _present(value.get('value'))
    return value is not None and not (isinstance(value, (str, list, dict)) and not value)


def _strings(value, name, allow_marker=False):
    if allow_marker and isinstance(value, dict) and value.get('status') in ('unknown', 'not_applicable', 'unreviewed'):
        return None
    _need(value is None or isinstance(value, list) and all(isinstance(v, str) and v for v in value),
          name + ' must be a list of non-empty strings')
    return value


def _mode_ref(value):
    if value is None or isinstance(value, dict) and value.get('status') in ('unknown', 'not_applicable', 'unreviewed'):
        return None
    _need(isinstance(value, str) and value, 'modeRef must be an id or an undetermined marker')
    return value


def _cand(family, scope, missing, anchors):
    seed = json.dumps([family, scope], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return dict(id='DFTX-' + sha256(seed.encode()).hexdigest()[:16].upper(), family=family, scope=scope,
                missing=sorted(missing), sourceAnchorRefs=sorted(set(anchors or [])), reviewState='candidate', generated=True)


def _candidates(spec):
    modes = spec.get('testModes', [])
    tests = spec.get('memoryTests', [])
    _need(isinstance(modes, list) and isinstance(tests, list), 'testModes and memoryTests must be lists')
    by_mode = {}
    for mode in modes:
        _need(isinstance(mode, dict) and isinstance(mode.get('id'), str) and mode['id'], 'Each test mode needs an id')
        _need(mode['id'] not in by_mode, 'Duplicate test mode id')
        _strings(mode.get('sourceAnchors'), 'sourceAnchors')
        by_mode[mode['id']] = mode
    seen = set()
    for test in tests:
        _need(isinstance(test, dict) and isinstance(test.get('id'), str) and test['id'], 'Each memory test needs an id')
        _need(test['id'] not in seen, 'Duplicate memory test id')
        seen.add(test['id'])
        _strings(test.get('sourceAnchors'), 'sourceAnchors')
        ref = _mode_ref(test.get('modeRef'))
        _need(ref is None or ref in by_mode, 'Memory test refers to an unknown mode')
    out = []
    for mid, mode in sorted(by_mode.items()):
        anchors = mode.get('sourceAnchors')
        for side, key in (('entry', 'entryConditions'), ('exit', 'exitConditions')):
            out.append(_cand('mode_entry_exit', dict(mode=mid, side=side), [] if _present(mode.get(key)) else [key], anchors))
        enable = mode.get('scanEnableRule')
        clocks = _strings(mode.get('clockRefs'), 'clockRefs', allow_marker=True)
        resets = _strings(mode.get('resetRules'), 'resetRules', allow_marker=True)
        for axis, items, key in (('clock', clocks, 'clockRefs'), ('reset', resets, 'resetRules')):
            for item in (items or [None]):
                miss = ([] if _present(enable) else ['scanEnableRule']) + ([] if item else [key])
                out.append(_cand('scan_enable_clock_reset', dict(mode=mid, axis=axis, ref=item), miss, anchors))
    for test in sorted(tests, key=lambda t: t['id']):
        tid, mode = test['id'], by_mode.get(_mode_ref(test.get('modeRef')))
        anchors = (test.get('sourceAnchors') or []) + ((mode or {}).get('sourceAnchors') or [])
        ops = _strings((mode or {}).get('allowedFunctionalOperations'), 'allowedFunctionalOperations', allow_marker=True)
        for op in (ops or [None]):
            miss = [k for k, ok in (('startEvent', _present(test.get('startEvent'))), ('modeRef', mode is not None),
                                    ('allowedFunctionalOperations', ops is not None)) if not ok]
            out.append(_cand('mbist_start_functional', dict(memoryTest=tid, functionalOperation=op), miss, anchors))
        out.append(_cand('done_repair', dict(memoryTest=tid),
                         [k for k in ('doneEvent', 'repairPolicy') if not _present(test.get(k))], anchors))
        out.append(_cand('fail_recovery', dict(memoryTest=tid),
                         [k for k, ok in (('resultRule', _present(test.get('resultRule'))),
                                          ('exitConditions', mode is not None and _present(mode.get('exitConditions')))) if not ok],
                         anchors))
    ids = [c['id'] for c in out]
    _need(len(set(ids)) == len(ids), 'Duplicate combination candidates')
    return out


def _axes(status, disposition, mapped):
    """Independent axes (docs/49 §4). Each is taken from the current disposition or stays unknown; none is inferred."""
    expectation = disposition.get('expectation')
    return dict(
        applicability={EXPLORED: 'applicable', NOT_APPLICABLE: 'not_applicable'}.get(status, UNKNOWN),
        reachability=disposition.get('reachability') or UNKNOWN,
        expectation='defined' if isinstance(expectation, str) and expectation.strip() else UNKNOWN,
        obligation='mapped' if mapped else 'unmapped',
        evidence='recorded' if status == EXPLORED else UNKNOWN)


def explore(spec, obligations=None):
    """Return candidates with status, 09 obligation links and counts. `obligations` is the set of known obligation ids."""
    _need(isinstance(spec, dict), 'Spec must be an object')
    profile, snapshot = spec.get('profile'), spec.get('snapshot')
    _need(isinstance(profile, str) and profile and isinstance(snapshot, str) and snapshot, 'profile and snapshot are required')
    known = None if obligations is None else set(obligations)
    items = {c['id']: c for c in _candidates(spec)}
    disp = {}
    for d in spec.get('dispositions', []):
        _need(isinstance(d, dict) and d.get('candidateId') in items, 'Disposition refers to an unknown candidate')
        _need(d['candidateId'] not in disp, 'Duplicate disposition')
        _need(d.get('status') in (EXPLORED, NOT_APPLICABLE), 'Disposition status must be explored or not_applicable')
        if d['status'] == NOT_APPLICABLE:
            _strings(d.get('sourceAnchorRefs'), 'sourceAnchorRefs')
            _need(isinstance(d.get('reason'), str) and d['reason'].strip() and d.get('sourceAnchorRefs'),
                  'not_applicable needs a reason and source anchors (no unsourced exclusion)')
        else:
            _strings(d.get('evidenceRefs'), 'evidenceRefs')
            _need(d.get('evidenceRefs'), 'explored needs evidence refs')
        if d.get('reachability') is not None:
            _need(d['reachability'] in ('reachable', 'unreachable'), 'reachability must be reachable or unreachable')
            if d['reachability'] == 'unreachable':
                _strings(d.get('sourceAnchorRefs'), 'sourceAnchorRefs')
                _need(d.get('sourceAnchorRefs'), 'unreachable needs source anchors (no unsourced exclusion)')
        disp[d['candidateId']] = d
    links = {}
    for link in spec.get('obligationLinks', []):
        _need(isinstance(link, dict) and link.get('candidateId') in items and isinstance(link.get('obligationId'), str),
              'Obligation link refers to an unknown candidate')
        _need(known is None or link['obligationId'] in known, 'Obligation link refers to an unknown obligation')
        links.setdefault(link['candidateId'], []).append(link['obligationId'])
    result = []
    for key, cand in sorted(items.items(), key=lambda kv: (FAMILIES.index(kv[1]['family']), kv[0])):
        d = disp.get(key)
        if cand['missing']:
            status = UNKNOWN
        elif d is None:
            status = UNEXPLORED
        elif d.get('profile') is None or d.get('snapshot') is None:
            status = UNKNOWN
        elif d['profile'] != profile or d['snapshot'] != snapshot:
            status = STALE
        else:
            status = d['status']
        current = d if status in (EXPLORED, NOT_APPLICABLE) else {}
        result.append(dict(cand, status=status, axes=_axes(status, current, bool(links.get(key))),
                           obligationRefs=sorted(set(links.get(key, []))),
                           obligationMapped=bool(links.get(key)),
                           reason=d.get('reason') if status == NOT_APPLICABLE else None))
    counts = {s: sum(r['status'] == s for r in result) for s in (UNKNOWN, UNEXPLORED, EXPLORED, NOT_APPLICABLE, STALE)}
    return dict(profile=profile, snapshot=snapshot, candidates=result, counts=counts,
                complete=bool(result) and counts[EXPLORED] + counts[NOT_APPLICABLE] == len(result),
                unmappedCandidateIds=[r['id'] for r in result if not r['obligationMapped'] and r['status'] != NOT_APPLICABLE])
