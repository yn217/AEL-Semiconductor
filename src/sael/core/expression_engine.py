"""Scope and compatibility gate of the expression engine (docs/90 §8.1).

The grammar is sael-expr-v1 of docs/12 §6. Bitwise, slice, concat and conditional
operators are later extension candidates and are never treated as grammar here.
Bits arithmetic stays unsupported until explicit cast / width contracts exist.
RTL expressions take a separate path (resolved types supplied by the SV adapter),
and M2 predicateText is never executed. Anything not backed by the spec is
reported as unsupported/unknown, never as a decided value.

Staged condition engine (docs/90 §8.3):
lex+parse -> scope resolution -> type check of the whole AST -> operation support check
-> dependency extraction -> evaluation -> diagnostics. Evaluation only starts when every
node passed the earlier stages, so a type error in an unevaluated branch is still an error.
No natural-language conversion, files, network or code execution; limits are provisional.
"""
import re
from fractions import Fraction

import expr_eval
from spec_expression import parse_condition, OPS

_Stop, MAX_DEPTH, MAX_NODES, MAX_WIDTH = expr_eval._Stop, expr_eval.MAX_DEPTH, expr_eval.MAX_NODES, expr_eval.MAX_WIDTH
GRAMMAR = 'sael-expr-v1'
SV_COMPATIBILITY = 'none'
MAX_INTEGER_BITS = expr_eval.MAX_INTEGER_BITS  # Resource limit, independent of specification width.
_LATER_EXTENSIONS = {'bit_and': 'bitwise', 'bit_or': 'bitwise', 'bit_xor': 'bitwise', 'bit_not': 'bitwise'}
_LATER_TOKENS = (('[', 'slice'), ('{', 'concat'), ('<<', 'shift'), ('>>', 'shift'),
                 ('?', 'conditional'), (':', 'conditional'))
_LITERAL = re.compile(r"[0-9]+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+")
_ARITHMETIC =('+', '-', '*', '/', '%')
_FUNCTIONS = ('is_known', 'min', 'max', 'ceil_div', 'wrap_inc', 'clog2')


def profile():
    return dict(grammar=GRAMMAR, svCompatible=False, svCompatibility=SV_COMPATIBILITY,
                laterExtensions=['bitwise', 'slice', 'concat', 'conditional'],
                bitsArithmetic='unsupported', rtlExpressions='separate_sv_adapter_path',
                predicateTextExecution='never')


def _later_kind(tree, text):
    def walk(node):
        if node['kind'] in _LATER_EXTENSIONS:
            return _LATER_EXTENSIONS[node['kind']]
        for key in ('left', 'right', 'operand'):
            if key in node and (found := walk(node[key])):
                return found
        for arg in node.get('args', []):
            if found := walk(arg):
                return found
        return None
    found = walk(tree)
    if found:
        return found
    bare = _LITERAL.sub(' ', text)
    for token, name in _LATER_TOKENS:
        if token in bare:
            return name
    return None


def evaluate_spec_expression(text, bindings=None, language=GRAMMAR, scope=None, *, stage_log=None):
    """Evaluate a specification expression under the sael-expr-v1 profile only."""
    if language != GRAMMAR:
        return dict(status='unsupported', diagnostics=[dict(
            code='LANGUAGE_VERSION', message=f'language {language!r} is not {GRAMMAR}')])
    if not isinstance(text, str):
        return dict(status='error', diagnostics=[dict(
            code='INVALID_SOURCE', message='Specification expression must be text')])
    if stage_log is not None:
        stage_log.extend(('lex', 'parse'))
    tree = _parse(text)
    if tree.get('budget'):
        return dict(status='limit', diagnostics=[dict(
            code='AST_LIMIT', message='expression exceeds the parser budget', budget=tree['budget'])])
    later = _later_kind(tree, text)
    if later:
        return dict(status='unsupported', diagnostics=[dict(
            code='LATER_EXTENSION', message=f'{later} is a later extension candidate, not in {GRAMMAR}')])
    if tree['kind'] == 'unknown' and any(op in text for op in _ARITHMETIC):
        return dict(status='unsupported', diagnostics=[dict(
            code='BITS_ARITHMETIC', message='arithmetic needs explicit cast/width contracts; unsupported')])
    result = analyze(tree, bindings, scope, stage_log=stage_log)
    refs = [item['text'] for item, _ in _walk(tree) if item['kind'] == 'ref']
    typed_refs = all(name in (bindings or {}) or (scope or {}).get(name) is not None for name in refs)
    if result['status'] == 'unknown' and not typed_refs and any(
            item['kind'] in expr_eval._ARITHMETIC for item, _ in _walk(tree)):
        # untyped operands cannot be told apart from Bits, whose arithmetic is unsupported
        return dict(status='unsupported', diagnostics=[dict(
            code='BITS_ARITHMETIC', message='arithmetic needs explicit cast/width contracts; unsupported')])
    return result


def evaluate_predicate_text(_text, _bindings=None):
    return dict(status='unsupported', diagnostics=[dict(
        code='PREDICATE_TEXT_NOT_EXECUTED', message='M2 predicateText is display text and is never executed')])


def evaluate_rtl_expression(_text, _bindings=None):
    return dict(status='unsupported', diagnostics=[dict(
        code='RTL_SEPARATE_PATH', message='RTL expressions need adapter-resolved types; not parsed as sael-expr-v1')])


STAGES = ('parse', 'scope', 'typecheck', 'operations', 'dependencies', 'evaluate', 'diagnostics')
_LOGIC = ('and', 'or')
_COMPARE = ('eq', 'ne', 'lt', 'le', 'gt', 'ge', 'case_eq', 'case_ne')


def _type_of(value):
    if value['type'] == 'Bits':
        return ('Bits', value['width'], value['signed'])
    if value['type'] == 'Enum':
        return ('Enum', value['enum'])
    return (value['type'],)


def _walk(item, depth=0):
    yield item, depth
    for key in ('operand', 'left', 'right'):
        if key in item:
            yield from _walk(item[key], depth + 1)
    for arg in item.get('args', []):
        yield from _walk(arg, depth + 1)


def _fail(status, code, message, stage):
    return dict(status=status, stage=stage, diagnostics=[dict(code=code, message=message)], dependencies=[])


def _node_shape_ok(item):
    if not isinstance(item, dict) or not isinstance(item.get('kind'), str):
        return False
    kind = item['kind']
    if 'args' in item and not isinstance(item['args'], list):
        return False
    if kind in ('literal', 'ref'):
        return isinstance(item.get('text'), str)
    if kind in ('group', 'not', 'bit_not', 'neg'):
        return isinstance(item.get('operand'), dict)
    if kind == 'call':
        return isinstance(item.get('name'), str) and isinstance(item.get('args'), list)
    if kind in {value[1] for value in OPS.values()}:
        return all(isinstance(item.get(side), dict) for side in ('left', 'right'))
    return kind == 'unknown'


def _require_bool(type_, op):
    if type_ is not None and type_[0] != 'Bool':
        raise _Stop('error', 'NOT_BOOL', f'{op} needs Bool operands, got {type_[0]}')


def _static_type(item, bindings, scope, deferred=None):
    def child(node):
        return _static_type(node, bindings, scope, deferred)

    def operation(check):
        try:
            return check()
        except _Stop as stop:
            if stop.status == 'unsupported' and deferred is not None:
                deferred.append(stop)
                return None
            raise

    kind = item['kind']
    if kind == 'group':
        return child(item['operand'])
    if kind == 'literal':
        return _type_of(expr_eval._literal(item['text']))
    if kind == 'ref':
        if item['text'] in bindings:
            expr_eval.check_binding(item['text'], bindings[item['text']])
            actual = _type_of(bindings[item['text']])
            declared = scope.get(item['text']) if scope is not None else None
            if declared is not None and tuple(declared) != actual:
                code = 'WIDTH_MISMATCH' if declared[0] == actual[0] == 'Bits' else 'TYPE_MISMATCH'
                raise _Stop('error', code, f"binding {item['text']} differs from its declared type")
            return actual
        return scope.get(item['text']) if scope else None
    if kind == 'not':
        _require_bool(child(item['operand']), '!')
        return ('Bool',)
    if kind in _LOGIC:
        for side in ('left', 'right'):
            _require_bool(child(item[side]), kind)
        return ('Bool',)
    if kind in _COMPARE:
        left, right = (child(item[side]) for side in ('left', 'right'))
        if kind not in ('eq', 'ne', 'case_eq', 'case_ne'):
            for side_type in (left, right):
                if side_type is not None and side_type[0] in ('Bool', 'Enum'):
                    raise _Stop('error', 'NOT_ORDERED', f'{side_type[0]} values have no order')
        if kind in ('case_eq', 'case_ne'):
            for side_type in (left, right):
                if side_type is not None and side_type[0] != 'Bits':
                    raise _Stop('error', 'TYPE_MISMATCH', f'{kind} needs Bits operands, got {side_type[0]}')
        if left is not None and right is not None and 'Numeric' in (left[0], right[0]):
            for side_type in (left, right):
                if side_type[0] not in ('Int', 'UInt', 'Numeric'):
                    raise _Stop('error', 'TYPE_MISMATCH', f'cannot compare {left[0]} with {right[0]}')
        elif left is not None and right is not None:
            if left[0] != right[0]:
                raise _Stop('error', 'TYPE_MISMATCH', f'cannot compare {left[0]} with {right[0]}')
            if left[0] == 'Enum' and left != right:
                raise _Stop('error', 'ENUM_MISMATCH', 'Enum comparison needs the same Enum type')
            if left != right:
                raise _Stop('error', 'WIDTH_MISMATCH', 'Bits operands need the same width and signedness')
        return ('Bool',)
    if kind == 'neg':
        operand = child(item['operand'])
        if operand is not None and operand[0] == 'Bits':
            return operation(lambda: _numeric_type('-', [operand]))
        if operand is not None and operand[0] not in ('Int', 'Numeric'):
            raise _Stop('error', 'TYPE_MISMATCH', f'unary - needs Int, got {operand[0]}')
        return operand if operand is not None else ('Numeric',)
    if kind == 'call':
        types = [child(arg) for arg in item['args']]
        if item['name'] not in _FUNCTIONS:
            stop = _Stop('unsupported', 'FUNCTION_NOT_ALLOWED', f"function {item['name']!r} is not in the allow-list")
            if deferred is not None:
                deferred.append(stop)
                return None
            raise stop
        return operation(lambda: _call_type(item['name'], types))
    if kind in expr_eval._ARITHMETIC:
        types = [child(item[side]) for side in ('left', 'right')]
        return operation(lambda: _numeric_type(expr_eval._ARITHMETIC[kind], types))
    if kind == 'unknown':
        raise _Stop('unsupported', 'UNSUPPORTED_SYNTAX', item.get('reason', 'unsupported expression'))
    raise _Stop('unsupported', 'UNSUPPORTED_NODE', f'unsupported node kind {kind!r}')


def _numeric_type(name, types):
    known = [t for t in types if t is not None]
    for t in known:
        if t[0] == 'Bits':
            raise _Stop('unsupported', 'BITS_ARITHMETIC', f'{name} on Bits is unsupported until width/sign/overflow are specified')
        if t[0] not in ('Int', 'UInt', 'Numeric'):
            raise _Stop('error', 'TYPE_MISMATCH', f'{name} needs Int/UInt operands, got {t[0]}')
    concrete = {t for t in known if t[0] != 'Numeric'}
    if len(concrete) > 1:
        raise _Stop('error', 'TYPE_MISMATCH', f'{name} needs the same type on both sides')
    return concrete.pop() if concrete else ('Numeric',)


_ARITY = {'is_known': 1, 'clog2': 1, 'ceil_div': 2, 'wrap_inc': 2}


def _call_type(name, types):
    if name in _ARITY and len(types) != _ARITY[name]:
        raise _Stop('error', 'ARITY', f'{name} takes {_ARITY[name]} argument(s)')
    if name == 'is_known':
        return ('Bool',)
    if name in ('min', 'max'):
        if not types:
            raise _Stop('error', 'ARITY', f'{name} needs at least 1 argument')
        return _numeric_type(name, types)
    for t in types:
        if t is not None and t[0] not in ('Int', 'UInt'):
            _numeric_type(name, [t])
    return ('UInt',)


def _valid_scope(scope):
    if scope is not None and (not isinstance(scope, dict) or any(
            not isinstance(name, str) or (type_ is not None and
            (not isinstance(type_, (tuple, list)) or not type_ or not isinstance(type_[0], str)
             or (type_[0] == 'Bits' and (len(type_) != 3 or type(type_[1]) is not int
                                         or type(type_[2]) is not bool))))
            for name, type_ in scope.items())):
        return False
    return True


def _typecheck(tree, bindings, scope):
    """Type and operation check of every node, including branches a short circuit would skip."""
    bindings = bindings or {}
    deferred = []
    try:
        for item, _ in _walk(tree):
            if item['kind'] == 'literal':
                expr_eval._literal(item['text'])
        _static_type(tree, bindings, scope, deferred)
    except _Stop as stop:
        return _fail(stop.status, stop.code, stop.message, 'typecheck' if stop.status == 'error' else 'operations')
    if deferred:
        stop = deferred[0]
        return _fail(stop.status, stop.code, stop.message, 'operations')
    return None


def _parse(text):
    # a node needs at most 2 tokens (group), so more tokens than 2*MAX_NODES means more than MAX_NODES nodes
    return parse_condition(text, max_chars=None, max_tokens=2 * MAX_NODES, max_depth=MAX_DEPTH, arithmetic=True)


def analyze(source, bindings=None, scope=None, cancelled=None, *, stage_log=None):
    """source: condition text or an AST from spec_expression. scope: optional {name: type tuple or None}
    of declared symbols; without it any name resolves as an observable that may be unobserved."""
    bindings = bindings or {}
    if not _valid_scope(scope):
        return _fail('error', 'BAD_SCOPE', 'invalid declared symbol type', 'scope')
    if isinstance(source, str):
        tree = _parse(source)
        if tree.get('budget'):
            return _fail('limit', 'AST_LIMIT', 'expression exceeds the depth or node limit', 'parse')
    else:
        tree = source
    count = 0
    for item, depth in _walk(tree):
        if not _node_shape_ok(item):
            return _fail('error', 'INVALID_AST', 'invalid expression node shape', 'parse')
        count += 1
        if depth + 1 > MAX_DEPTH or count > MAX_NODES:
            return _fail('limit', 'AST_LIMIT', 'expression exceeds the depth or node limit', 'parse')
    later = (_later_kind(tree, source) if isinstance(source, str) else
             next((_LATER_EXTENSIONS[item['kind']] for item, _ in _walk(tree)
                   if item['kind'] in _LATER_EXTENSIONS), None))
    if later:
        return _fail('unsupported', 'LATER_EXTENSION', f'{later} is not in {GRAMMAR}', 'parse')
    for item, _ in _walk(tree):
        if item['kind'] == 'unknown':
            return _fail('unsupported', 'UNSUPPORTED_SYNTAX', item.get('reason', 'unsupported expression'), 'parse')
    # Names are collected for scope resolution; publish dependencies only after
    # the entire tree passes static type and supported-operation checks.
    refs = sorted({item['text'] for item, _ in _walk(tree) if item['kind'] == 'ref'})
    if stage_log is not None:
        stage_log.append('scope')
    if scope is not None:
        missing = [name for name in refs if name not in scope]
        if missing:
            return _fail('error', 'UNRESOLVED_SYMBOL', f'symbol not in scope: {", ".join(missing)}', 'scope')
    if stage_log is not None:
        stage_log.append('typecheck')
    failure = _typecheck(tree, bindings, scope)
    if failure:
        return failure
    if stage_log is not None:
        stage_log.extend(('operations', 'dependencies', 'evaluate'))
    result = expr_eval.evaluate(tree, bindings, cancelled=cancelled)
    if stage_log is not None:
        stage_log.append('diagnostics')
    result.update(stage='evaluate', dependencies=refs)
    return result

# Operation semantics of docs/90 §8.4 on typed values (no parsing, no RTL inference).
# Values: Bool{value}, Int{value}, UInt{value}, Bits{width,signed,bits}, Enum{enum,value},
# Quantity{unit,value[,domain]}. Results: dict(status, value?|code,message). A missing
# input is None and yields `unknown`; error/unsupported/limit are never hidden by Bool short-circuiting.
_PREFIX = {'k': Fraction(10**3), 'M': Fraction(10**6), 'G': Fraction(10**9),
           'm': Fraction(1, 10**3), 'u': Fraction(1, 10**6), 'n': Fraction(1, 10**9), 'p': Fraction(1, 10**12)}
_UNITS = {'bit': ('data', Fraction(1)), 'byte': ('data', Fraction(8)), 'Hz': ('freq', Fraction(1)),
          's': ('time', Fraction(1)), 'W': ('power', Fraction(1)), 'J': ('energy', Fraction(1))}
_FIXED = {'cycle': ('cycle', Fraction(1)), 'mm2': ('area', Fraction(1))}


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
    if number.bit_length() > MAX_INTEGER_BITS:
        raise _Stop('limit', 'INTEGER_LIMIT', 'integer exceeds the evaluation resource limit')
    return dict(type=kind, value=number)


def _same_int(op, a, b):
    if not (_is_int(a) and _is_int(b)):
        if 'Bits' in (a['type'], b['type']):
            raise _Stop('unsupported', 'BITS_ARITHMETIC',
                        f'{op} on Bits is unsupported until width/sign/overflow are specified')
        raise _err('TYPE_MISMATCH', f'{op} needs Int/UInt operands')
    if a['type'] != b['type']:
        raise _err('TYPE_MISMATCH', f'{op} needs the same type, got {a["type"]} and {b["type"]}')
    if a.get('domain') != b.get('domain'):
        raise _err('DOMAIN_MISMATCH', f'{op} needs the same clock domain')


def _domain_tag(name, args):
    domains = {a.get('domain') for a in args if a is not None}
    if len(domains) > 1:
        raise _err('DOMAIN_MISMATCH', f'{name} needs the same clock domain')
    domain = next(iter(domains - {None}), None)
    return {} if domain is None else dict(domain=domain)


def _bits(v, op):
    if v['type'] != 'Bits':
        raise _err('TYPE_MISMATCH', f'{op} needs Bits, got {v["type"]}')
    if not (isinstance(v.get('bits'), str) and type(v.get('width')) is int and v.get('width') == len(v['bits']) > 0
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
        result = dict(type=known[0]['type'], value=(min if name == 'min' else max)(a['value'] for a in known))
        if 'domain' in known[0]:
            result['domain'] = known[0]['domain']
        return result
    if name in ('ceil_div', 'wrap_inc'):
        if len(args) != 2:
            raise _err('ARITY', f'{name} takes 2 arguments')
        tag = _domain_tag(name, args)
        numbers = [None if a is None else _integer(a, name) for a in args]
        if None in numbers:
            return None
        x, y = numbers
        if name == 'ceil_div':
            if x < 0 or y <= 0:
                raise _err('DOMAIN', 'ceil_div needs a non-negative dividend and a positive divisor')
            return dict(_int('UInt', -(-x // y)), **tag)
        if y <= 0 or not 0 <= x < y:
            raise _err('DOMAIN', 'wrap_inc needs a positive depth and 0 <= x < depth')
        return dict(_int('UInt', (x + 1) % y), **tag)
    if name == 'clog2':
        if len(args) != 1:
            raise _err('ARITY', 'clog2 takes 1 argument')
        tag = _domain_tag(name, args)
        if args[0] is None:
            return None
        n = _integer(args[0], name)
        if n <= 0:
            raise _err('DOMAIN', 'clog2 needs a positive integer')
        return dict(_int('UInt', (n - 1).bit_length()), **tag)
    raise _Stop('unsupported', 'FUNCTION_NOT_ALLOWED', f'function {name!r} is not in the allow-list')


def _apply(op, args):
    if op in ('+', '-', '*', '/', '%'):
        a, b = args
        if a is None or b is None:
            known = a or b
            if known is not None:
                _same_int(op, known, known)
            if op in ('/', '%') and b is not None and b['value'] == 0:
                raise _err('DIV_ZERO', 'division by zero')
            return None
        _same_int(op, a, b)
        tag = _domain_tag(op, args)
        x, y = a['value'], b['value']
        if op in ('/', '%'):
            if y == 0:
                raise _err('DIV_ZERO', 'division by zero')
            q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
            return dict(_int(a['type'], q if op == '/' else x - q * y), **tag)
        if op == '*' and x and y and x.bit_length() + y.bit_length() - 1 > MAX_INTEGER_BITS:
            raise _Stop('limit', 'INTEGER_LIMIT', 'integer product exceeds the evaluation resource limit')
        result = x + y if op == '+' else x - y if op == '-' else x * y
        return dict(_int(a['type'], result), **tag)
    if op in _CMP:
        a, b = args
        if a is None or b is None:
            known = a if a is not None else b
            if known is not None and op in ('<', '<=', '>', '>=') and known['type'] in ('Bool', 'Enum'):
                raise _err('NOT_ORDERED', f"{known['type']} values have no order")
            return None
        pair = _compare(op, a, b)
        return None if pair is None else dict(type='Bool', value=_CMP[op](*pair))
    if op in ('===', '!=='):
        a, b = args
        for operand in args:
            if operand is not None:
                _bits(operand, op)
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


def _check_value(v):
    if v is None:
        return
    if not isinstance(v, dict):
        raise _err('BAD_VALUE', 'operand must be a typed value')
    kind = v.get('type')
    if kind == 'Bits':
        _bits(v, 'operand')
    elif kind == 'Bool':
        if type(v.get('value')) is not bool:
            raise _err('BAD_VALUE', 'Bool needs a boolean value')
    elif kind in ('Int', 'UInt'):
        if type(v.get('value')) is not int or (kind == 'UInt' and v['value'] < 0):
            raise _err('BAD_VALUE', 'integer operand is invalid')
        if v['value'].bit_length() > MAX_INTEGER_BITS:
            raise _Stop('limit', 'INTEGER_LIMIT', 'integer exceeds the evaluation resource limit')
    elif kind == 'Enum':
        if not all(isinstance(v.get(k), str) and v[k] for k in ('enum', 'value')):
            raise _err('BAD_VALUE', 'Enum needs a type and member')
    elif kind == 'Quantity':
        if type(v.get('value')) not in (int, Fraction) or not isinstance(v.get('unit'), str) or not v['unit']:
            raise _err('BAD_VALUE', 'Quantity needs a number and unit')
    else:
        raise _err('BAD_VALUE', 'unknown operand type')


def apply(op, *args):
    """Apply an operator or allow-listed function. A None argument is an unobserved input."""
    try:
        if not isinstance(op, str):
            raise _err('BAD_OPERATOR', 'operator must be text')
        if op in _BINARY and len(args) != 2:
            raise _err('ARITY', f'{op} takes 2 operands')
        if op in ('!', '~') and len(args) != 1:
            raise _err('ARITY', f'{op} takes 1 operand')
        for arg in args:
            _check_value(arg)
        value = _call(op, list(args)) if op.isidentifier() else _apply(op, list(args))
    except _Stop as stop:
        return dict(status=stop.status, code=stop.code, message=stop.message)
    if value is None:
        if any(arg is None for arg in args):
            return dict(status='unknown', code='UNOBSERVED', message='an operand was not observed')
        if op in (*_CMP, '===', '!=='):
            if any(_has_xz(arg) for arg in args):
                return dict(status='unknown', code='XZ_COMPARISON', message='comparison contains X/Z')
        return dict(status='unknown', code='UNKNOWN', message='an operand is unobserved or has X/Z')
    return dict(status='value', value=value)


def prev(samples, offset, domain):
    """prev: the explicitly selected past sample of an explicit clock domain, or unknown when not captured."""
    if type(offset) is not int or offset < 0:
        return dict(status='error', code='DOMAIN', message='prev needs a non-negative sample offset')
    if not isinstance(domain, str) or not domain:
        return dict(status='error', code='DOMAIN_MISSING', message='prev needs an explicit clock domain')
    if offset >= len(samples) or samples[offset] is None:
        return dict(status='unknown', code='MISSING_SAMPLE', message='past sample is not available')
    sample = samples[offset]
    try:
        _check_value(sample)
    except _Stop as stop:
        return dict(status=stop.status, code=stop.code, message=stop.message)
    if sample.get('domain') != domain:
        return dict(status='error', code='DOMAIN_MISMATCH', message='past sample is in another clock domain')
    return dict(status='value', value=sample)
