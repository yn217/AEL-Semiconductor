"""Expand an address-space contract (docs/50 §9.3) into SEPARATE exploration candidates.

Input is a neutral dict taken from the specification (never from RTL). Every output is a candidate
(reviewState=candidate, generated=True, exploration=unexplored): it is neither approved nor verified.
Anything the spec leaves open becomes an `unknown` gap candidate instead of a filled-in value. Probes that
cannot exist (e.g. `end` at the top of the address space) are listed as `notApplicable` with a reason, which
is different from `unexplored`. Each candidate names the 09 obligation kind it must be mapped to; no
obligation ID or approval is invented here.
"""
from hashlib import sha256
import json
from sael.core.address_space import classify_overlap

UNEXPLORED = 'unexplored'
NOT_APPLICABLE = 'notApplicable'
OPERATIONS = ('read', 'write')


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _int(value):
    return type(value) is int


def _item(kind, scope, detail, anchors, expected=None, unknown=False):
    seed = json.dumps([kind, scope], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return dict(id=('ADDRX-' + sha256(seed.encode()).hexdigest()[:16].upper()), kind=kind, scope=scope, detail=detail,
                expected=None if unknown else expected, status='unknown' if unknown else 'defined',
                exploration=UNEXPLORED, obligationKind=kind, registerAs='interaction_candidate',
                sourceAnchorRefs=sorted(anchors or []), reviewState='candidate', generated=True)


def _skipped(kind, scope, reason):
    seed = json.dumps([kind, scope], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return dict(id='ADDRX-' + sha256(seed.encode()).hexdigest()[:16].upper(), kind=kind, scope=scope,
                exploration=NOT_APPLICABLE, reason=reason)


def _validate(space):
    _need(isinstance(space, dict), 'Address space must be an object')
    bits = space.get('addressBits')
    _need(_int(bits) and bits >= 1, 'addressBits must be a positive integer')
    _need(bits <= 4096, 'addressBits exceeds the 4096-bit exploration budget')
    _need(space.get('unit', 'byte') == 'byte', 'Only byte-normalised regions are supported (unit must be byte)')
    regions = space.get('regions')
    _need(isinstance(regions, list) and regions, 'regions must be a non-empty list')
    ids = []
    for r in regions:
        _need(isinstance(r, dict) and isinstance(r.get('id'), str), 'Each region needs a string id')
        _need(_int(r.get('base')) and r['base'] >= 0, 'Region %s: base must be a non-negative integer' % r['id'])
        _need(_int(r.get('size')) and r['size'] > 0, 'Region %s: size must be a positive integer' % r['id'])
        _need(r['base'] + r['size'] <= 1 << bits, 'Region %s exceeds the address space' % r['id'])
        ids.append(r['id'])
    _need(len(set(ids)) == len(ids), 'Region ids must be unique')
    for r in regions:
        _need(r.get('aliasRef') is None or r['aliasRef'] in ids, 'Region %s: aliasRef refers to an unknown region' % r['id'])
    for t in space.get('translations', []):
        _need(isinstance(t, dict) and isinstance(t.get('id'), str) and t.get('regionRef') in ids
              and t.get('kind') in ('remap', 'offset'), 'Each translation needs id, kind (remap/offset) and a known regionRef')
        _need(t.get('offset') is None or _int(t['offset']), 'Translation offset must be an integer')
    for width in space.get('accessWidths', []):
        _need(_int(width) and width > 0, 'accessWidths must be positive integers')
    return bits, regions


def _verdict_region(r):
    return {'id': r['id'], 'aliasRef': r.get('aliasRef'), 'translationRef': r.get('translationRef'),
            'anchor': (r.get('sourceAnchors') or [None])[0], 'priority': r.get('priority')}


def _owners(regions, address):
    return [r['id'] for r in regions if r['base'] <= address < r['base'] + r['size']]


def explore(space):
    bits, regions = _validate(space)
    top = 1 << bits
    miss = space.get('decodeMissPolicy')
    out, skipped = [], []
    ordered = sorted(regions, key=lambda r: (r['base'], r['id']))

    for r in ordered:
        end = r['base'] + r['size']
        anchors = r.get('sourceAnchors')
        probes = (('base-1', r['base'] - 1), ('base', r['base']), ('end-1', end - 1), ('end', end))
        for label, address in probes:
            scope = dict(region=r['id'], probe=label, address=address)
            if address < 0 or address >= top:
                skipped.append(_skipped('boundary', scope, 'address is outside the %d-bit address space' % bits))
                continue
            inside = label in ('base', 'end-1')
            owners = _owners(regions, address)
            if inside:
                out.append(_item('addr_boundary', scope, 'first/last byte of the region', anchors,
                                 r.get('targetRef'), unknown=r.get('targetRef') is None))
            elif len(owners) == 1:
                out.append(_item('addr_boundary', scope, 'byte just outside the region belongs to a neighbour', anchors, owners[0]))
            elif owners:
                out.append(_item('addr_boundary', dict(scope, owners=owners), 'byte just outside lies in overlapping regions; '
                                 'decode priority decides', anchors, unknown=True))
            else:
                out.append(_item('addr_decode_miss', scope, 'byte just outside the region maps to no region', anchors,
                                 miss, unknown=not miss))

        # alignment
        for width in sorted(set(space.get('accessWidths', []))):
            aligned = r['base'] + (-r['base'] % width)
            misaligned = r['base'] if r['base'] % width else r['base'] + 1
            for label, address in (('aligned', aligned), ('misaligned', misaligned)):
                scope = dict(region=r['id'], width=width, alignment=label, address=address)
                if not (r['base'] <= address and address + width <= end):
                    skipped.append(_skipped('alignment', scope, 'access of %d bytes does not fit in the region' % width))
                    continue
                if label == 'aligned' and address % width:
                    skipped.append(_skipped('alignment', scope, 'no aligned address exists in the region'))
                    continue
                policy = space.get('misalignedPolicy')
                if label == 'misaligned' and width == 1:
                    skipped.append(_skipped('alignment', scope, 'a 1-byte access cannot be misaligned'))
                    continue
                out.append(_item('addr_alignment', scope, label + ' access',
                                 anchors, 'accepted' if label == 'aligned' else policy,
                                 unknown=label == 'misaligned' and not policy))

        # permissions
        perms = r.get('permissions')
        for op in OPERATIONS:
            scope = dict(region=r['id'], operation=op)
            if not isinstance(perms, dict) or op not in perms:
                out.append(_item('addr_permission', scope, 'permission for this operation is not stated', anchors, unknown=True))
                continue
            out.append(_item('addr_permission', scope, 'permitted' if perms[op] else 'denied', anchors,
                             'allowed' if perms[op] else space.get('permissionViolationPolicy'),
                             unknown=not perms[op] and not space.get('permissionViolationPolicy')))

        # burst crossing the upper edge
        scope = dict(region=r['id'], address=end - 1, lengthBytes=2)
        if end >= top:
            skipped.append(_skipped('burst_cross', scope, 'region ends at the top of the address space'))
        else:
            following = _owners(regions, end)
            kind = 'into region ' + following[0] if len(following) == 1 else 'into undecoded space' if not following else 'into overlapping regions'
            policy = space.get('crossBoundaryPolicy')
            out.append(_item('addr_burst_cross', dict(scope, crosses=kind), 'access starting at end-1 spans the region end',
                             anchors, policy, unknown=not policy))

    # overlaps: explicit alias vs unexplained
    trs = {t['id']: {'kind': t['kind']} for t in space.get('translations', [])}
    for i, a in enumerate(ordered):
        for b in ordered[i + 1:]:
            if max(a['base'], b['base']) < min(a['base'] + a['size'], b['base'] + b['size']):
                scope = dict(regions=sorted([a['id'], b['id']]))
                explicit = a.get('aliasRef') == b['id'] or b.get('aliasRef') == a['id']
                anchors = set(a.get('sourceAnchors') or []) | set(b.get('sourceAnchors') or [])
                if explicit:
                    verdict = classify_overlap(_verdict_region(a), _verdict_region(b), trs)
                    same_target = (verdict['class'] == 'explicit_alias' and bool(a.get('targetRef'))
                                   and a.get('targetRef') == b.get('targetRef')
                                   and bool(a.get('sourceAnchors')) and bool(b.get('sourceAnchors')))
                    out.append(_item('addr_alias', scope, 'alias target and decode priority require evidence', anchors,
                                     'same_target' if same_target else None, unknown=not same_target))
                else:
                    out.append(_item('addr_overlap_undefined', scope, 'regions overlap without a stated alias or decode priority',
                                     anchors, unknown=True))

    for t in space.get('translations', []):
        r = next(x for x in regions if x['id'] == t['regionRef'])
        for label, address in (('base', r['base']), ('end-1', r['base'] + r['size'] - 1)):
            scope = dict(translation=t['id'], region=r['id'], probe=label, address=address)
            known = (_int(t.get('offset')) and address + t['offset'] >= 0 and t.get('mode') and t.get('sourceAnchors'))
            out.append(_item('addr_remap', scope, t['kind'] + ' translation', t.get('sourceAnchors'),
                             address + t['offset'] if known else None, unknown=not known))

    reset = space.get('resetPolicy')
    out.append(_item('addr_reset', dict(scope='address map'), 'map contents after reset', space.get('sourceAnchors'),
                     reset, unknown=not reset))
    key = lambda r: (r['kind'], json.dumps(r['scope'], sort_keys=True))
    return dict(profileId=space.get('profileId'), specVersion=space.get('specVersion'),
                candidates=sorted(out, key=key), notApplicable=sorted(skipped, key=key))
