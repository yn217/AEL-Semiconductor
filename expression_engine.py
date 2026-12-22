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

import expr_eval
from expr_eval import MAX_DEPTH, MAX_NODES, _Stop, _literal, _valid_binding, evaluate
from spec_expression import parse_condition

GRAMMAR = 'sael-expr-v1'
SV_COMPATIBILITY = 'none'
_LATER_EXTENSIONS = {'bit_and': 'bitwise', 'bit_or': 'bitwise', 'bit_xor': 'bitwise', 'bit_not': 'bitwise'}
_LATER_TOKENS = (('[', 'slice'), ('{', 'concat'), ('<<', 'shift'), ('>>', 'shift'),
                 ('?', 'conditional'), (':', 'conditional'))
_LITERAL = re.compile(r"[0-9]+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+")
_ARITHMETIC =('+', '-', '*', '/', '%')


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
        return None
    found = walk(tree)
    if found:
        return found
    bare = _LITERAL.sub(' ', text)
    for token, name in _LATER_TOKENS:
        if token in bare:
            return name
    return None


def evaluate_spec_expression(text, bindings=None, language=GRAMMAR):
    """Evaluate a specification expression under the sael-expr-v1 profile only."""
    if language != GRAMMAR:
        return dict(status='unsupported', diagnostics=[dict(
            code='LANGUAGE_VERSION', message=f'language {language!r} is not {GRAMMAR}')])
    tree = parse_condition(text)
    later = _later_kind(tree, text)
    if later:
        return dict(status='unsupported', diagnostics=[dict(
            code='LATER_EXTENSION', message=f'{later} is a later extension candidate, not in {GRAMMAR}')])
    if tree['kind'] == 'unknown' and any(op in text for op in _ARITHMETIC):
        return dict(status='unsupported', diagnostics=[dict(
            code='BITS_ARITHMETIC', message='arithmetic needs explicit cast/width contracts; unsupported')])
    return evaluate(tree, bindings)


def evaluate_predicate_text(_text, _bindings=None):
    return dict(status='unsupported', diagnostics=[dict(
        code='PREDICATE_TEXT_NOT_EXECUTED', message='M2 predicateText is display text and is never executed')])


def evaluate_rtl_expression(_text, _bindings=None):
    return dict(status='unsupported', diagnostics=[dict(
        code='RTL_SEPARATE_PATH', message='RTL expressions need adapter-resolved types; not parsed as sael-expr-v1')])


STAGES = ('parse', 'scope', 'typecheck', 'operations', 'dependencies', 'evaluate', 'diagnostics')
_LOGIC = ('and', 'or')
_COMPARE = ('eq', 'ne', 'lt', 'le', 'gt', 'ge')


def _type_of(value):
    if value['type'] == 'Bits':
        return ('Bits', value['width'], value['signed'])
    return (value['type'],)


def _walk(item, depth=0):
    yield item, depth
    for key in ('operand', 'left', 'right'):
        if key in item:
            yield from _walk(item[key], depth + 1)


def _fail(status, code, message, stage):
    return dict(status=status, stage=stage, diagnostics=[dict(code=code, message=message)], dependencies=[])


def _require_bool(type_, op):
    if type_ is not None and type_[0] != 'Bool':
        raise _Stop('error', 'NOT_BOOL', f'{op} needs Bool operands, got {type_[0]}')


def _static_type(item, bindings, scope):
    kind = item['kind']
    if kind == 'group':
        return _static_type(item['operand'], bindings, scope)
    if kind == 'literal':
        return _type_of(_literal(item['text']))
    if kind == 'ref':
        if item['text'] in bindings:
            value = bindings[item['text']]
            if value.get('type') not in ('Bool', 'Int', 'Bits') or not _valid_binding(value):
                raise _Stop('error', 'BAD_BINDING', f"binding {item['text']} is not a valid typed value")
            return _type_of(value)
        return scope.get(item['text']) if scope else None
    if kind == 'not':
        _require_bool(_static_type(item['operand'], bindings, scope), '!')
        return ('Bool',)
    if kind in _LOGIC:
        for side in ('left', 'right'):
            _require_bool(_static_type(item[side], bindings, scope), kind)
        return ('Bool',)
    if kind in _COMPARE:
        left, right = (_static_type(item[side], bindings, scope) for side in ('left', 'right'))
        if left is not None and right is not None:
            if left[0] != right[0]:
                raise _Stop('error', 'TYPE_MISMATCH', f'cannot compare {left[0]} with {right[0]}')
            if left != right:
                raise _Stop('error', 'WIDTH_MISMATCH', 'Bits operands need the same width and signedness')
            if left[0] == 'Bool' and kind not in ('eq', 'ne'):
                raise _Stop('error', 'NOT_ORDERED', 'Bool values have no order')
        return ('Bool',)
    raise _Stop('unsupported', 'UNSUPPORTED_NODE', f'unsupported node kind {kind!r}')


def analyze(source, bindings=None, scope=None):
    """source: condition text or an AST from spec_expression. scope: optional {name: type tuple or None}
    of declared symbols; without it any name resolves as an observable that may be unobserved."""
    bindings = bindings or {}
    tree = parse_condition(source) if isinstance(source, str) else source
    count = 0
    for item, depth in _walk(tree):
        count += 1
        if depth + 1 > MAX_DEPTH or count > MAX_NODES:
            return _fail('limit', 'AST_LIMIT', 'expression exceeds the depth or node limit', 'parse')
    for item, _ in _walk(tree):
        if item['kind'] == 'unknown':
            return _fail('unsupported', 'UNSUPPORTED_SYNTAX', item.get('reason', 'unsupported expression'), 'parse')
    refs = sorted({item['text'] for item, _ in _walk(tree) if item['kind'] == 'ref'})
    if scope is not None:
        missing = [name for name in refs if name not in scope and name not in bindings]
        if missing:
            return _fail('error', 'UNRESOLVED_SYMBOL', f'symbol not in scope: {", ".join(missing)}', 'scope')
    try:
        for item, _ in _walk(tree):
            if item['kind'] == 'literal':
                _literal(item['text'])
        _static_type(tree, bindings, scope)
    except _Stop as stop:
        return _fail(stop.status, stop.code, stop.message, 'typecheck' if stop.status == 'error' else 'operations')
    result = expr_eval.evaluate(tree, bindings)
    result.update(stage='evaluate', dependencies=refs)
    return result
