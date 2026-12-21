"""Operation semantics of docs/90 §8.4 on typed values (no parsing, no RTL inference).

Values: Bool{value}, Int{value}, UInt{value}, Bits{width,signed,bits}, Enum{enum,value},
Quantity{unit,value[,domain]}. Results: dict(status, value?|code,message). A missing
input is None and yields `unknown`; error/unsupported/limit are never hidden by Bool short-circuiting.
"""
from fractions import Fraction

MAX_WIDTH = 4096
_PREFIX = {'k': Fraction(10**3), 'M': Fraction(10**6), 'G': Fraction(10**9),
           'm': Fraction(1, 10**3), 'u': Fraction(1, 10**6), 'n': Fraction(1, 10**9), 'p': Fraction(1, 10**12)}
_UNITS = {'bit': ('data', Fraction(1)), 'byte': ('data', Fraction(8)), 'Hz': ('freq', Fraction(1)),
          's': ('time', Fraction(1)), 'W': ('power', Fraction(1)), 'J': ('energy', Fraction(1))}
_FIXED = {'cycle': ('cycle', Fraction(1)), 'mm2': ('area', Fraction(1))}


class _Stop(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _err(code, message):
    return _Stop('error', code, message)


def _unit(text):
    if text in _FIXED:
        return _FIXED[text]
    if text in _UNITS:
        return _UNITS[text]
    if text[:1] in _PREFIX and text[1:] in _UNITS:
        dim, scale = _UNITS[text[1:]]
        return dim, scale * _PREFIX[text[0]]
    raise _err('UNKNOWN_UNIT', f'unit {text!r} is not in the 12 unit list')


def _is_int(v):
    return v['type'] in ('Int', 'UInt')


def _int(kind, number):
    if kind == 'UInt' and number < 0:
        raise _err('UINT_NEGATIVE', 'UInt result is negative')
    return dict(type=kind, value=number)


def _same_int(op, a, b):
    if not (_is_int(a) and _is_int(b)):
        if 'Bits' in (a['type'], b['type']):
            raise _Stop('unsupported', 'BITS_ARITHMETIC',
                        f'{op} on Bits is unsupported until width/sign/overflow are specified')
        raise _err('TYPE_MISMATCH', f'{op} needs Int/UInt operands')
    if a['type'] != b['type']:
        raise _err('TYPE_MISMATCH', f'{op} needs the same type, got {a["type"]} and {b["type"]}')


def _bits(v, op):
    if v['type'] != 'Bits':
        raise _err('TYPE_MISMATCH', f'{op} needs Bits, got {v["type"]}')
    if not (isinstance(v.get('bits'), str) and v.get('width') == len(v['bits']) > 0
            and isinstance(v.get('signed'), bool) and not set(v['bits']) - set('01xz')):
        raise _err('BAD_VALUE', 'malformed Bits value')
    if v['width'] > MAX_WIDTH:
        raise _Stop('limit', 'WIDTH_LIMIT', f'Bits width exceeds {MAX_WIDTH}')


def _bits_pair(op, a, b):
    _bits(a, op)
    _bits(b, op)
    if (a['width'], a['signed']) != (b['width'], b['signed']):
        raise _err('WIDTH_MISMATCH', f'{op} needs the same width and signedness')


def _has_xz(v):
    return v['type'] == 'Bits' and bool(set(v['bits']) & set('xz'))


def _bits_number(v):
    n = int(v['bits'], 2)
    return n - (1 << v['width']) if v['signed'] and v['bits'][0] == '1' else n


def _quantity(a, b):
    for v in (a, b):
        if type(v.get('value')) not in (int, Fraction):
            raise _err('BAD_VALUE', 'Quantity needs a numeric value')
    (da, sa), (db, sb) = _unit(a['unit']), _unit(b['unit'])
    if da != db:
        raise _err('UNIT_MISMATCH', f'{a["unit"]} and {b["unit"]} have different dimensions')
    if da == 'cycle' and (not a.get('domain') or a.get('domain') != b.get('domain')):
        raise _err('DOMAIN_MISMATCH', 'cycle quantities need the same explicit clock domain')
    return Fraction(a['value']) * sa, Fraction(b['value']) * sb


_CMP = {'<': lambda x, y: x < y, '<=': lambda x, y: x <= y, '>': lambda x, y: x > y,
        '>=': lambda x, y: x >= y, '==': lambda x, y: x == y, '!=': lambda x, y: x != y}


def _compare(op, a, b):
    ordered = op in ('<', '<=', '>', '>=')
    if a['type'] == 'Quantity' and b['type'] == 'Quantity':
        return _quantity(a, b)
    if a['type'] == 'Enum' and b['type'] == 'Enum':
        if ordered:
            raise _err('NOT_ORDERED', 'Enum values have no order')
        if a.get('enum') != b.get('enum'):
            raise _err('ENUM_MISMATCH', 'Enum comparison needs the same Enum type')
        return a['value'], b['value']
    if a['type'] == 'Bool' and b['type'] == 'Bool':
        if ordered:
            raise _err('NOT_ORDERED', 'Bool values have no order')
        return a['value'], b['value']
    if a['type'] == 'Bits' or b['type'] == 'Bits':
        _bits_pair(op, a, b)
        if _has_xz(a) or _has_xz(b):
            return None
        return _bits_number(a), _bits_number(b)
    if _is_int(a) and _is_int(b):
        _same_int(op, a, b)
        return a['value'], b['value']
    raise _err('TYPE_MISMATCH', f'{op} cannot compare {a["type"]} with {b["type"]}')


def _truth(v, op):
    if v is None:
        return None
    if v['type'] != 'Bool':
        raise _err('NOT_BOOL', f'{op} needs Bool; implicit truth of {v["type"]} is forbidden')
    return v['value']


def _integer(v, op):
    if not _is_int(v):
        raise _err('TYPE_MISMATCH', f'{op} needs Int/UInt')
    return v['value']


def _call(name, args):
    if name == 'is_known':
        if len(args) != 1:
            raise _err('ARITY', 'is_known takes 1 argument')
        if args[0] is None:
            return None
        if args[0]['type'] == 'Bits':
            _bits(args[0], name)
        return dict(type='Bool', value=not _has_xz(args[0]))
    if name in ('min', 'max'):
        if not args:
            raise _err('ARITY', f'{name} needs at least 1 argument')
        known = [a for a in args if a is not None]
        for a in known:
            _same_int(name, known[0], a)
        if len(known) != len(args):
            return None
        return dict(type=known[0]['type'], value=(min if name == 'min' else max)(a['value'] for a in known))
    if name in ('ceil_div', 'wrap_inc'):
        if len(args) != 2:
            raise _err('ARITY', f'{name} takes 2 arguments')
        numbers = [None if a is None else _integer(a, name) for a in args]
        if None in numbers:
            return None
        x, y = numbers
        if name == 'ceil_div':
            if x < 0 or y <= 0:
                raise _err('DOMAIN', 'ceil_div needs a non-negative dividend and a positive divisor')
            return _int('UInt', -(-x // y))
        if y <= 0 or not 0 <= x < y:
            raise _err('DOMAIN', 'wrap_inc needs a positive depth and 0 <= x < depth')
        return _int('UInt', (x + 1) % y)
    if name == 'clog2':
        if len(args) != 1:
            raise _err('ARITY', 'clog2 takes 1 argument')
        if args[0] is None:
            return None
        n = _integer(args[0], name)
        if n <= 0:
            raise _err('DOMAIN', 'clog2 needs a positive integer')
        return _int('UInt', (n - 1).bit_length())
    raise _Stop('unsupported', 'FUNCTION_NOT_ALLOWED', f'function {name!r} is not in the allow-list')


def _apply(op, args):
    if op in ('+', '-', '*', '/', '%'):
        a, b = args
        if a is None or b is None:
            known = a or b
            if known is not None:
                _same_int(op, known, known)
            return None
        _same_int(op, a, b)
        x, y = a['value'], b['value']
        if op in ('/', '%'):
            if y == 0:
                raise _err('DIV_ZERO', 'division by zero')
            q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
            return _int(a['type'], q if op == '/' else x - q * y)
        return _int(a['type'], {'+': x + y, '-': x - y, '*': x * y}[op])
    if op in _CMP:
        a, b = args
        if a is None or b is None:
            return None
        pair = _compare(op, a, b)
        return None if pair is None else dict(type='Bool', value=_CMP[op](*pair))
    if op in ('===', '!=='):
        a, b = args
        if a is None or b is None:
            return None
        _bits_pair(op, a, b)
        same = a['bits'] == b['bits']
        return dict(type='Bool', value=same if op == '===' else not same)
    if op == '!':
        t = _truth(args[0], op)
        return None if t is None else dict(type='Bool', value=not t)
    if op in ('&&', '||'):
        left, right = (_truth(v, op) for v in args)
        short = op == '||'
        if left is short or right is short:
            return dict(type='Bool', value=short)
        return None if left is None or right is None else dict(type='Bool', value=not short)
    if op == '~':
        if args[0] is None:
            return None
        _bits(args[0], op)
        flip = {'0': '1', '1': '0', 'x': 'x', 'z': 'x'}
        return dict(type='Bits', width=args[0]['width'], signed=args[0]['signed'],
                    bits=''.join(flip[c] for c in args[0]['bits']))
    raise _Stop('unsupported', 'OPERATOR_NOT_ALLOWED', f'operator {op!r} is not defined')


_BINARY = ('+', '-', '*', '/', '%', '===', '!==', '&&', '||', *_CMP)


def apply(op, *args):
    """Apply an operator or allow-listed function. A None argument is an unobserved input."""
    try:
        if op in _BINARY and len(args) != 2:
            raise _err('ARITY', f'{op} takes 2 operands')
        if op in ('!', '~') and len(args) != 1:
            raise _err('ARITY', f'{op} takes 1 operand')
        value = _call(op, list(args)) if op.isidentifier() else _apply(op, list(args))
    except _Stop as stop:
        return dict(status=stop.status, code=stop.code, message=stop.message)
    if value is None:
        return dict(status='unknown', code='UNKNOWN', message='an operand is unobserved or has X/Z')
    return dict(status='value', value=value)


def prev(samples, offset):
    """prev: the explicitly selected past sample, or unknown when it was not captured."""
    if type(offset) is not int or offset < 0:
        return dict(status='error', code='DOMAIN', message='prev needs a non-negative sample offset')
    if offset >= len(samples) or samples[offset] is None:
        return dict(status='unknown', code='MISSING_SAMPLE', message='past sample is not available')
    return dict(status='value', value=samples[offset])
