"""Candidate byte-addressed CSR write analysis (docs/37 §3, §8.3).

The caller supplies one resolved profile's register geometry and explicit policy.
Payload bytes and byte-enable bits are in increasing address order. Response and
field effects are independent. No bus protocol defaults or reserved values are inferred.
"""

from . import csr_model


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def analyze_write(block, request, policy):
    """Analyze a write using resolved byte offsets, register permissions and outcome rules.

    `responses` maps hit/miss/misaligned/denied/crossesRegister to
    {code, accepted, noWriteEffect?}. Acceptance and absence of effects are
    independently stated. `sourceAnchors` identifies the supplied policy.
    """
    if not all(isinstance(x, dict) for x in (block, request, policy)):
        raise ValueError('block, request and policy must be mappings')
    base, alignment, endian = block.get('baseBytes'), block.get('alignmentBytes'), block.get('endianness')
    address, size = request.get('address'), request.get('sizeBytes')
    if (not _integer(base) or not _integer(alignment, 1) or endian not in ('little', 'big')
            or not _integer(address) or not _integer(size, 1) or size > 128):
        raise ValueError('valid byte geometry, endianness and bounded request required')
    data, enable = request.get('dataBytes'), request.get('byteEnable')
    if (not isinstance(data, (list, tuple)) or len(data) != size
            or not all(_integer(b) and b <= 255 for b in data)
            or not _integer(enable) or enable >= 1 << size):
        raise ValueError('dataBytes and byteEnable must describe the requested bytes')
    roles = request.get('roles')
    if not isinstance(roles, list) or not all(isinstance(r, str) and r for r in roles):
        raise ValueError('explicit request roles required')
    registers = block.get('registers')
    if not isinstance(registers, list):
        raise ValueError('resolved registers required')
    spans = []
    for reg in registers:
        if (not isinstance(reg, dict) or not isinstance(reg.get('name'), str) or not reg['name']
                or not _integer(reg.get('offsetBytes')) or not _integer(reg.get('widthBits'), 8)
                or reg['widthBits'] > 1024 or reg['widthBits'] % 8):
            raise ValueError('registers need names and byte-multiple widths up to 1024 bits')
        start = base + reg['offsetBytes']
        spans.append((start, start + reg['widthBits'] // 8, reg))
    matches = [(a, b, r) for a, b, r in spans if a <= address < b]
    reg = None
    if address % alignment:
        outcome = 'misaligned'
    elif len(matches) > 1:
        return dict(outcome='unknown', response=None, effects=None, reason='ambiguous register address')
    elif not matches:
        outcome = 'miss'
    else:
        start, end, reg = matches[0]
        # A request that touches any second register cannot be safely projected onto one field map.
        if address + size > end or any(a < address + size and address < b and r is not reg for a, b, r in spans):
            outcome = 'crossesRegister'
        else:
            permissions = reg.get('writeRoles')
            if not isinstance(permissions, list) or not all(isinstance(r, str) and r for r in permissions):
                outcome = 'unknown'
            else:
                outcome = 'hit' if set(roles).intersection(permissions) else 'denied'
    if outcome == 'unknown':
        return dict(outcome=outcome, response=None, effects=None, reason='write permission undefined')
    anchors = policy.get('sourceAnchors')
    rules = policy.get('responses')
    rule = rules.get(outcome) if isinstance(rules, dict) else None
    if (not isinstance(anchors, list) or not anchors or not all(isinstance(a, str) and a for a in anchors)
            or not isinstance(rule, dict) or not isinstance(rule.get('code'), str)
            or type(rule.get('accepted')) is not bool):
        return dict(outcome=outcome, response=None, effects=None, reason='response policy undefined')
    result = dict(outcome=outcome, response=rule['code'], accepted=rule['accepted'], effects=None,
                  sourceAnchors=list(anchors), register=reg['name'] if reg else None)
    if not rule['accepted']:
        if rule.get('noWriteEffect') is True:
            result['effects'] = dict(status='held', fields=[])
        return result
    if outcome != 'hit' or reg is None:
        return dict(result, reason='accepted request has no unique writable target')
    fields, width = reg.get('fields'), reg['widthBits']
    if not isinstance(fields, list) or not all(isinstance(f, dict) for f in fields):
        return dict(result, reason='field map undefined')
    findings = csr_model.check_register(width, fields)
    if any(f['code'] in ('BAD_WIDTH', 'BAD_RANGE', 'OUT_OF_RANGE', 'OVERLAP', 'ALIAS_RANGE_MISMATCH',
                         'ALIAS_TARGET_MISSING', 'DUPLICATE_NAME', 'MISSING_NAME') for f in findings):
        return dict(result, reason='invalid field map', findings=findings)
    by_name = {f['name']: f for f in fields}
    for f in fields:
        if f.get('aliasOf') is not None:
            target = by_name.get(f['aliasOf'])
            if (not target or target.get('aliasOf') is not None or target is f
                    or (f.get('lsb'), f.get('msb'), f.get('access')) !=
                       (target.get('lsb'), target.get('msb'), target.get('access'))):
                return dict(result, reason='alias update semantics unresolved')
    old = request.get('old')
    if not _integer(old) or old >= 1 << width:
        return dict(result, reason='pre-state undefined')
    value = lanes = 0
    for i, byte in enumerate(data):
        index = address - start + i
        lane = index if endian == 'little' else width // 8 - 1 - index
        value |= byte << (8 * lane)
        if enable >> i & 1:
            lanes |= 1 << lane
    # An alias describes the same bits, so it is not a second update.
    canonical = [f for f in fields if f.get('aliasOf') is None]
    rows = csr_model.sw_write(width, canonical, old, value, lanes)
    owned = 0
    for f in canonical:
        owned |= ((1 << (f['msb'] - f['lsb'] + 1)) - 1) << f['lsb']
    result['effects'] = dict(status='analyzed', fields=rows,
        unownedWriteMask=csr_model._lane_mask(width, lanes) & ~owned, findings=findings)
    return result
