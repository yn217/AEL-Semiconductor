"""Candidate §8.4 boundary checks around the existing typed operator engine."""
from sael.core.expression_engine import apply, prev, GRAMMAR

_COMPARE = ('<', '<=', '>', '>=', '==', '!=', '===', '!==')
_LOGIC = ('&&', '||')


def apply_reviewed(operator, *operands, language=GRAMMAR):
    """Apply defined operations without hiding a known invalid operand behind missing data.

    Missing operands stay unknown. Validation of a known operand uses the
    existing operator rules, and its provisional result is never published.
    """
    if language != GRAMMAR:
        return dict(status='unsupported', code='LANGUAGE_VERSION', message='Unsupported expression profile')
    if len(operands) == 2 and any(v is None for v in operands):
        known = next((v for v in operands if v is not None), None)
        if known is not None and operator in _COMPARE + _LOGIC:
            check = apply(operator, known, known)
            if check['status'] in ('error', 'unsupported', 'limit'):
                return check
        if operator in ('/', '%') and operands[0] is None and isinstance(operands[1], dict):
            divisor = operands[1]
            if divisor.get('type') in ('Int', 'UInt') and type(divisor.get('value')) is int and divisor['value'] == 0:
                return dict(status='error', code='DIV_ZERO', message='division by zero')
    return apply(operator, *operands)


def previous_sample(samples, offset, domain):
    """Reuse the explicit-domain sample rule without inventing missing samples."""
    return prev(samples, offset, domain)
