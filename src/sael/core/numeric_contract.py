"""docs/38 s7 NUM-AT-01 (operand format mismatch) and NUM-D04 (stall hold) checks."""


def check_operand_formats(op, result):
    diags = []
    widths = (op.get('width'), result.get('width'))
    if 'unknown' in widths or None in widths:
        diags.append('width_unknown')
    elif widths[0] != widths[1]:
        diags.append('width_mismatch')
    signs = (op.get('signed'), result.get('signed'))
    if not all(type(s) is bool for s in signs):
        diags.append('signedness_unknown')
    elif signs[0] != signs[1]:
        diags.append('signedness_mismatch')
    return diags


def check_stall_hold(trace):
    """A cycle with valid=1 and ready=0 must be followed by the same tag and data."""
    violations = []
    for i in range(1, len(trace)):
        prev, cur = trace[i - 1], trace[i]
        if not (prev.get('valid') and not prev.get('ready')):
            continue
        for field in ('tag', 'data'):
            if cur.get(field) != prev.get(field):
                violations.append({'cycle': i, 'field': field,
                                   'expected': prev.get(field), 'actual': cur.get(field)})
    return {'ok': not violations, 'violations': violations}
