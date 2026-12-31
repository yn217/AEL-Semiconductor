"""Bounded evaluator for the conservative condition AST of spec_expression.

L03 / REM-033, docs/90 §8. Only operations with a defined meaning produce a value.
Four-state data (X/Z in a value), an unobserved reference, an unsupported construct,
a typing/width error and a resource limit are reported as different statuses.
Nothing is inferred from RTL, and M2 predicate text is never executed.
"""
import hashlib
import json
import re
from fractions import Fraction

from spec_expression import parse_condition

MAX_DEPTH = 128
MAX_NODES = 10000
MAX_WIDTH = 4096
MAX_INTEGER_BITS = 8192
STATUSES = ('value', 'unknown', 'unsupported', 'error', 'limit', 'cancelled')
_BITS = {'b': 1, 'o': 3, 'h': 4}


class _Stop(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _bool(value):
    return dict(type='Bool', value=value)


def _to_int(digits, base=10):
    # Bound conversion before allocating a large integer, including on Python
    # versions without the interpreter's decimal conversion limit.
    significant = digits.lstrip('-').lstrip('0')
    if base == 10 and len(significant) > 2467:
        raise _Stop('limit', 'INTEGER_LIMIT', 'integer exceeds the evaluation resource limit')
    try:
        value = int(digits, base)
    except ValueError:
        raise _Stop('limit', 'INT_LITERAL_TOO_LARGE', 'integer literal exceeds the conversion limit') from None
    if value.bit_length() > MAX_INTEGER_BITS:
        raise _Stop('limit', 'INTEGER_LIMIT', 'integer exceeds the evaluation resource limit')
    return value


def _literal(text):
    if "'" not in text:
        return dict(type='Int', value=_to_int(text))
    width_text, rest = text.split("'", 1)
    if len(width_text.lstrip('0')) > len(str(MAX_WIDTH)) or len(width_text) > 32:
        raise _Stop('limit', 'WIDTH_LIMIT', 'Bits width exceeds the evaluation limit')
    signed = rest[0] in 'sS'
    rest = rest[1:] if signed else rest
    base, digits = rest[0].lower(), rest[1:].lower().replace('_', '').replace('?', 'z')
    if len(digits) > MAX_WIDTH:
        raise _Stop('limit', 'WIDTH_LIMIT', 'Bits literal exceeds the evaluation limit')
    width = int(width_text)
    if width < 1:
        raise _Stop('error', 'BAD_WIDTH', 'Bits width must be positive')
    if width > MAX_WIDTH:
        raise _Stop('limit', 'WIDTH_LIMIT', f'Bits width {width} exceeds {MAX_WIDTH}')
    if base == 'd':
        if any(c in 'xz' for c in digits):
            raise _Stop('unsupported', 'DECIMAL_XZ', 'x/z in a decimal literal is not supported')
        number = _to_int(digits)
        if number >= 1 << width:
            raise _Stop('error', 'LITERAL_OVERFLOW', f'{text} does not fit in {width} bits')
        bits = format(number, 'b').zfill(width)
    else:
        step = _BITS[base]
        bits = ''.join(c * step if c in 'xz' else format(int(c, 16 if base == 'h' else 8), f'0{step}b')
                       for c in digits)
        if len(bits) > width and bits[:len(bits) - width].strip('0'):
            raise _Stop('error', 'LITERAL_OVERFLOW', f'{text} does not fit in {width} bits')
        bits = bits[-width:].zfill(width) if len(bits) >= width else (
            (bits[0] if bits[0] in 'xz' else '0') * (width - len(bits)) + bits)
    return dict(type='Bits', width=width, signed=signed, bits=bits)


_COMPARISONS = ('eq', 'ne', 'lt', 'le', 'gt', 'ge')
_COMPARE_SYMBOL = {'eq': '==', 'ne': '!=', 'lt': '<', 'le': '<=', 'gt': '>', 'ge': '>='}


def _valid_binding(value):
    kind = value.get('type')
    if kind == 'Bool':
        return type(value.get('value')) is bool
    if kind == 'Int':
        return type(value.get('value')) is int
    if kind == 'UInt':
        return type(value.get('value')) is int and value['value'] >= 0
    if kind == 'Enum':
        return all(isinstance(value.get(key), str) and value[key] for key in ('enum', 'value'))
    if kind == 'Quantity':
        return (type(value.get('value')) in (int, Fraction) and isinstance(value.get('unit'), str)
                and bool(value['unit']))
    return (type(value.get('width')) is int and type(value.get('signed')) is bool
            and isinstance(value.get('bits'), str) and len(value['bits']) == value['width'] > 0
            and not set(value['bits']) - set('01xz'))


def check_binding(name, value):
    if not isinstance(value, dict):
        raise _Stop('error', 'BAD_BINDING', f'binding {name} is not a typed value')
    if type(value.get('width')) is int and value['width'] > MAX_WIDTH:
        raise _Stop('limit', 'WIDTH_LIMIT', f'binding {name} width {value["width"]} exceeds {MAX_WIDTH}')
    if value.get('type') not in ('Bool', 'Int', 'UInt', 'Bits', 'Enum', 'Quantity'):
        raise _Stop('error', 'BAD_BINDING', f"binding {name} has no supported type")
    if not _valid_binding(value):
        raise _Stop('error', 'BAD_BINDING', f"binding {name} is not a valid {value['type']} value")


def _known(value):
    return value['type'] != 'Bits' or not set(value['bits']) & set('xz')


def _comparable(a, b):
    if a['type'] != b['type']:
        raise _Stop('error', 'TYPE_MISMATCH', f"cannot compare {a['type']} with {b['type']}")
    if a['type'] == 'Bool':
        return
    if a['type'] == 'Bits' and (a['width'], a['signed']) != (b['width'], b['signed']):
        raise _Stop('error', 'WIDTH_MISMATCH', 'Bits operands need the same width and signedness')


_ARITHMETIC = {'add': '+', 'sub': '-', 'mul': '*', 'div': '/', 'mod': '%'}


def _applied(result, diagnostics):
    if result['status'] == 'value':
        return result['value']
    if result['status'] == 'unknown':
        if not any(d['code'] == result['code'] for d in diagnostics):
            diagnostics.append(dict(code=result['code'], message=result['message']))
        return None
    raise _Stop(result['status'], result['code'], result['message'])


def _same_domain(a, b):
    """An Int carrying a clock domain is a cycle count; docs/90 §8.4 requires the domains to match."""
    if a is not None and b is not None and a.get('domain') != b.get('domain'):
        raise _Stop('error', 'DOMAIN_MISMATCH', 'cycle values need the same explicit clock domain')


def _truth(value, op):
    if value is None:
        return None
    if value['type'] != 'Bool':
        raise _Stop('error', 'NOT_BOOL', f"{op} needs Bool operands, got {value['type']}")
    return value['value']


def evaluate(tree, bindings=None, cancelled=None):
    """Return dict(status, value?, diagnostics). `unknown` carries a code: UNOBSERVED or FOUR_STATE."""
    bindings = bindings or {}
    diagnostics, count = [], [0]

    def node(item, depth):
        if cancelled is not None and cancelled():
            raise _Stop('cancelled', 'CANCELLED', 'evaluation was cancelled')
        count[0] += 1
        if depth > MAX_DEPTH or count[0] > MAX_NODES:
            raise _Stop('limit', 'AST_LIMIT', 'expression exceeds the evaluation budget')
        kind = item['kind']
        if kind == 'unknown':
            raise _Stop('unsupported', 'UNSUPPORTED_SYNTAX', item.get('reason', 'unsupported expression'))
        if kind == 'group':
            return node(item['operand'], depth + 1)
        if kind == 'literal':
            return _literal(item['text'])
        if kind == 'ref':
            if item['text'] not in bindings:
                diagnostics.append(dict(code='UNOBSERVED', ref=item['text']))
                return None
            value = bindings[item['text']]
            check_binding(item['text'], value)
            return value
        if kind == 'not':
            truth = _truth(node(item['operand'], depth + 1), '!')
            return None if truth is None else _bool(not truth)
        if kind == 'neg':
            operand = node(item['operand'], depth + 1)
            if operand is None:
                return None
            if operand['type'] == 'Bits':
                raise _Stop('unsupported', 'BITS_ARITHMETIC', 'arithmetic on Bits is unsupported until width/sign/overflow are specified')
            if operand['type'] != 'Int':
                raise _Stop('error', 'TYPE_MISMATCH', f"unary - needs Int, got {operand['type']}")
            return dict(operand, value=-operand['value'])
        if kind in ('and', 'or'):
            left, right = (_truth(node(item[side], depth + 1), kind) for side in ('left', 'right'))
            short = kind == 'or'
            if left is short or right is short:
                return _bool(short)
            return None if left is None or right is None else _bool(not short)
        if kind == 'call':
            import expression_engine
            args = [node(arg, depth + 1) for arg in item['args']]
            return _applied(expression_engine.apply(item['name'], *args), diagnostics)
        if kind not in _COMPARISONS and kind not in ('case_eq', 'case_ne') and kind not in _ARITHMETIC:
            raise _Stop('unsupported', 'UNSUPPORTED_NODE', f'unsupported node kind {kind!r}')
        left, right = node(item['left'], depth + 1), node(item['right'], depth + 1)
        if kind in _ARITHMETIC:
            import expression_engine
            _same_domain(left, right)
            result = _applied(expression_engine.apply(_ARITHMETIC[kind], left, right), diagnostics)
            if result is not None and left and right and 'domain' in left:
                result = dict(result, domain=left['domain'])
            return result
        if kind in ('case_eq', 'case_ne'):
            if left is None or right is None:
                return None
            import expression_engine
            result = expression_engine.apply('===' if kind == 'case_eq' else '!==', left, right)
            if result['status'] != 'value':
                raise _Stop(result['status'], result['code'], result['message'])
            return result['value']
        if left is None or right is None:
            return None
        _comparable(left, right)
        _same_domain(left, right)
        if not (_known(left) and _known(right)):
            diagnostics.append(dict(code='FOUR_STATE', operator=kind))
            return None
        import expression_engine
        result = expression_engine.apply(_COMPARE_SYMBOL[kind], left, right)
        if result['status'] != 'value':
            raise _Stop(result['status'], result['code'], result['message'])
        return result['value']

    try:
        value = node(tree, 0)
    except _Stop as stop:
        return dict(status=stop.status, diagnostics=diagnostics + [dict(code=stop.code, message=stop.message)])
    if value is None:
        return dict(status='unknown', diagnostics=diagnostics)
    # A resolved Bits value may contain x/z. Preserve those digits as a value;
    # only an operation requiring a known value (e.g. ==) returns unknown.
    return dict(status='value', value=value, diagnostics=diagnostics)


def binding_from_text(text):
    """Parse one --bind value for the CLI: true/false, a decimal integer or a sized literal such as 8'b01xx_0011.
    Anything else is a ValueError, never a silently guessed value."""
    if text in ('true', 'false'):
        return _bool(text == 'true')
    digits = {'b': '01xXzZ?', 'o': '0-7xXzZ?', 'd': '0-9', 'h': '0-9a-fA-F_xXzZ?'}
    try:
        match = re.fullmatch(r"([0-9]+)(?:'([sS]?)([bBoOdDhH])([0-9a-fA-F_xXzZ?]+))?", text)
        if not match:
            raise ValueError(f'unsupported binding literal: {text!r}')
        if match.group(3):
            base = match.group(3).lower()
            if int(match.group(1)) < 1:
                raise ValueError(f'a binding needs a width of at least 1 bit: {text!r}')
            body = match.group(4).replace('_', '')
            allowed = digits[base].replace('0-7', '01234567').replace('0-9', '0123456789') + ('_' if base == 'h' else '')
            if not body or any(c not in allowed + '_' for c in body):
                raise ValueError(f'invalid digits for base {base} in binding literal: {text!r}')
        return _literal(text)
    except _Stop as stop:
        raise ValueError(f'{stop.code}: {stop.message}') from None
    except (ValueError, IndexError) as exc:
        raise ValueError(str(exc)) from None


def _tag_error(context, bindings):
    if context is not None and not isinstance(context, dict):
        return dict(status='error', diagnostics=[dict(code='BAD_CONTEXT', message='context must be an object')])
    keys = ('snapshotId', 'profileId', 'domain', 'phase', 'cycleOffset')
    expected = {} if context is None else {key: context[key] for key in keys if key in context}
    for name, value in sorted((bindings or {}).items()):
        if not isinstance(value, dict):
            return dict(status='error', diagnostics=[dict(
                code='BAD_BINDING', message=f'binding {name} is not a typed value')])
        for key in keys:
            if key not in value:
                if context is not None and key in context:
                    return dict(status='error', diagnostics=[dict(
                        code='CONTEXT_MISMATCH', message=f'binding {name} is missing {key}')])
                continue
            if key not in expected:
                expected[key] = value[key]
            elif value[key] != expected[key]:
                return dict(status='error', diagnostics=[dict(
                    code='CONTEXT_MISMATCH', message=f'binding {name} has {key} {value[key]!r}, '
                    f'expected {expected[key]!r}')])
    return None


def evaluate_condition(text, bindings=None, *, cancelled=None, context=None, scope=None):
    try:
        payload = json.dumps(dict(text=text, bindings=bindings or {}, context=context, scope=scope),
                             sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
        digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()
    except (TypeError, ValueError):
        return dict(status='error', diagnostics=[dict(code='BAD_INPUT', message='input must be JSON serializable')])
    mismatch = _tag_error(context, bindings)
    if mismatch:
        return dict(mismatch, inputDigest=digest)
    tree = parse_condition(text, max_chars=None, max_tokens=2 * MAX_NODES, max_depth=MAX_DEPTH, arithmetic=True)
    if tree.get('budget'):
        result = dict(status='limit', diagnostics=[dict(
            code='AST_LIMIT', message='expression exceeds the depth or node limit')])
    else:
        import expression_engine
        result = expression_engine.analyze(tree, bindings, scope, cancelled=cancelled)
    return dict(result, inputDigest=digest)


def resolve_updates(writes):
    """Merge simultaneous writes computed from one pre-state; differing writes to one target are undefined (docs/90 §8.4)."""
    post = {}
    for write in writes:
        target, value = write['target'], write['value']
        if target in post and post[target] != value:
            return dict(status='error', diagnostics=[dict(
                code='CONFLICTING_WRITE', message=f'{target} is written with different values in one step')])
        post[target] = value
    return dict(status='value', value=post, diagnostics=[])


def evaluate_in_context(text, context, bindings=None):
    """Evaluate under an EvalContext (docs/90 §2); see evaluate_condition for the snapshot/profile check."""
    return evaluate_condition(text, bindings, context=context or {})


def oracle_verdict(case, result):
    """A fixed oracle case passes only when it was executed (inputDigest present) and matches."""
    if result is None or not result.get('inputDigest'):
        return 'not_run'
    expected = case['expected']
    if result['status'] != expected['status']:
        return 'fail'
    if 'value' in expected:
        actual = None
        if result['status'] == 'value':
            value = result['value']
            actual = value['value'] if value['type'] in ('Bool', 'Int', 'UInt') else value
        if str(actual).lower() != str(expected['value']).lower():
            return 'fail'
    return 'pass'
