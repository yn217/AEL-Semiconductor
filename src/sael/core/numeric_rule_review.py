"""Candidate §8.2 numeric analysis boundary using the existing Core rules."""
from . import datapath_numeric as numeric


def review_numeric_rules(request, expected_identity):
    """Evaluate explicit numeric rules for a fixed snapshot/profile/spec version.

    Mathematical range analysis and stage precision remain separate outputs.
    No RTL values or unspecified overflow/float policies are supplied here.
    """
    identity = request.get('identity') if isinstance(request, dict) else None
    if (not isinstance(identity, (list, tuple)) or len(identity) != 3 or
        not all(isinstance(v, str) and v for v in identity) or
        not isinstance(expected_identity, (list, tuple)) or tuple(identity) != tuple(expected_identity)):
        return dict(status='unknown', reason='scope or version mismatch')
    operation = request.get('operation')
    if operation == 'integer_sum':
        bounds = numeric.integer_sum_ranges(request.get('operandPairs'), request.get('initialRange', (0, 0)),
                                            request.get('reductionOrder'))
        if bounds['status'] != 'ok':
            return bounds
        value = request.get('mathValue')
        stages_input = request.get('stages', [])
        if (value is not None and (type(value) is not int or not bounds['total']['range'][0] <= value <= bounds['total']['range'][1]) or
            not isinstance(stages_input, list) or not all(isinstance(s, dict) for s in stages_input)):
            return dict(status='unknown', reason='invalid mathematical value or stage format')
        stages = numeric.stage_values(value, stages_input) if value is not None else None
        return dict(status='ok' if stages is None or all(s['status'] == 'ok' for s in stages['stages']) else 'unknown',
                    bounds=bounds, stageAnalysis=stages)
    if operation == 'nearest_even':
        value = numeric.divide_nearest_even(request.get('value'), request.get('divisor'))
        return dict(status='unknown') if value is None else dict(status='ok', value=value)
    if operation == 'overflow':
        return numeric.apply_overflow(request.get('value'), request.get('width'), request.get('signed'), request.get('policy'))
    if operation == 'float_profile':
        if not isinstance(request.get('features'), dict) or not isinstance(request.get('adoptedScope'), (dict, type(None))):
            return dict(status='unknown', reason='float scope not specified')
        return numeric.check_float_profile(request.get('features') or {}, request.get('adoptedScope'))
    if operation == 'bits':
        return numeric.bits_operation_status(request.get('operator'), request.get('oracleRef'))
    return dict(status='unknown', reason='operation not specified or supported')
