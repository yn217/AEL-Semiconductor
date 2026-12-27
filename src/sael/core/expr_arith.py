"""Typed integer arithmetic and builtin functions of docs/90 §8.4 (REM-033).

Int/UInt are arbitrary precision. A fixed-width result is a separate, explicit
operation (`truncate`) so the extended value and the width-limited value are never
conflated. Bits arithmetic is unsupported until cast/width contracts exist.
Results use the evaluator statuses: value / unknown / unsupported / error.
"""
from expr_eval import MAX_WIDTH

_INTEGER_TYPES = ('Int', 'UInt')


def _ok(kind, value):
    return dict(status='value', value=dict(type=kind, value=value), diagnostics=[])


def _fail(status, code, message):
    return dict(status=status, diagnostics=[dict(code=code, message=message)])


def _valid(value):
    return (isinstance(value, dict) and value.get('type') in _INTEGER_TYPES
            and type(value.get('value')) is int and (value['type'] == 'Int' or value['value'] >= 0))


def _operand_problem(args):
    for arg in args:
        if isinstance(arg, dict) and arg.get('type') == 'Bits':
            return _fail('unsupported', 'BITS_ARITHMETIC', 'Bits arithmetic needs explicit cast/width contracts')
    known = [arg for arg in args if arg is not None]
    if not all(_valid(arg) for arg in known):
        return _fail('error', 'TYPE_MISMATCH', 'operands must be valid Int or UInt values')
    if len({arg['type'] for arg in known}) > 1:
        return _fail('error', 'TYPE_MISMATCH', 'operands must have the same type')
    if len(known) != len(args):
        return _fail('unknown', 'UNOBSERVED', 'an operand was not observed')
    return None


def binary(op, a, b):
    problem = _operand_problem([a, b])
    if problem:
        return problem
    kind, x, y = a['type'], a['value'], b['value']
    if op in ('/', '%'):
        if y == 0:
            return _fail('error', 'DIVIDE_BY_ZERO', f'{op} by zero')
        quotient = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
        result = quotient if op == '/' else x - quotient * y
    elif op in ('+', '-', '*'):
        result = {'+': x + y, '-': x - y, '*': x * y}[op]
    else:
        return _fail('unsupported', 'UNSUPPORTED_OPERATOR', f'operator {op!r} is not an integer operator')
    if kind == 'UInt' and result < 0:
        return _fail('error', 'UINT_NEGATIVE', 'UInt result is negative')
    return _ok(kind, result)


def truncate(value, width):
    """Width-limited view of an unsigned result; reports whether information was lost."""
    if not _valid(value) or value['type'] != 'UInt' or type(width) is not int or not 0 < width <= MAX_WIDTH:
        return _fail('error', 'BAD_TRUNCATE', 'truncate needs a UInt and a width in 1..%d' % MAX_WIDTH)
    kept = value['value'] % (1 << width)
    return dict(status='value', value=dict(type='UInt', value=kept, width=width),
                extended=value['value'], overflow=kept != value['value'], diagnostics=[])


def call(name, *args):
    if name in ('min', 'max'):
        if not args:
            return _fail('error', 'ARITY', f'{name} needs at least one argument')
        problem = _operand_problem(list(args))
        return problem or _ok(args[0]['type'], (min if name == 'min' else max)(a['value'] for a in args))
    if name == 'clog2':
        problem = len(args) != 1 and _fail('error', 'ARITY', 'clog2 takes one argument') or _operand_problem(args)
        if problem:
            return problem
        n = args[0]['value']
        return _ok('UInt', (n - 1).bit_length()) if n > 0 else _fail('error', 'DOMAIN', 'clog2 needs a positive integer')
    if name == 'ceil_div':
        problem = len(args) != 2 and _fail('error', 'ARITY', 'ceil_div takes two arguments') or _operand_problem(args)
        if problem:
            return problem
        n, d = args[0]['value'], args[1]['value']
        if n < 0 or d <= 0:
            return _fail('error', 'DOMAIN', 'ceil_div needs a non-negative dividend and a positive divisor')
        return _ok(args[0]['type'], -(-n // d))
    if name == 'wrap_inc':
        problem = len(args) != 2 and _fail('error', 'ARITY', 'wrap_inc takes two arguments') or _operand_problem(args)
        if problem:
            return problem
        x, depth = args[0]['value'], args[1]['value']
        if depth <= 0 or not 0 <= x < depth:
            return _fail('error', 'DOMAIN', 'wrap_inc needs depth > 0 and 0 <= x < depth')
        return _ok(args[0]['type'], (x + 1) % depth)
    return _fail('unsupported', 'FUNCTION_NOT_ALLOWED', f'function {name!r} is not in the allow list')
