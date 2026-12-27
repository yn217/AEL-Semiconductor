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
    """Per stage: a cycle with valid=1 and ready=0 must be followed by the same tag and data.

    Rows carry an optional 'stage'; rows of different stages are never compared with each other.
    valid retention during a stall is not stated in docs/38, so it is not judged here.
    """
    violations = []
    last = {}
    for i, row in enumerate(trace):
        stage = row.get('stage')
        prev = last.get(stage)
        last[stage] = (i, row)
        if prev is None:
            continue
        pi, prow = prev
        if not (prow.get('valid') and not prow.get('ready')):
            continue
        for field in ('tag', 'data'):
            if row.get(field) != prow.get(field):
                violations.append({'stage': stage, 'cycle': i, 'field': field,
                                   'expected': prow.get(field), 'actual': row.get(field)})
    return {'ok': not violations, 'violations': violations}
