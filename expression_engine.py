"""Scope and compatibility gate of the expression engine (docs/90 §8.1).

The grammar is sael-expr-v1 of docs/12 §6. Bitwise, slice, concat and conditional
operators are later extension candidates and are never treated as grammar here.
Bits arithmetic stays unsupported until explicit cast / width contracts exist.
RTL expressions take a separate path (resolved types supplied by the SV adapter),
and M2 predicateText is never executed. Anything not backed by the spec is
reported as unsupported/unknown, never as a decided value.
"""
import re

from expr_eval import evaluate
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
