"""Bounded two-state check of simple combinational candidates.

Assumes identically named references denote the same one-bit input. This is
not SV equivalence, elaboration, timing verification or approval.
"""
from itertools import product
import re
from spec_expression import parse_condition, parse_expected


def _literal(text):
    if text in ('0', "1'b0", "1'B0"):
        return False
    if text in ('1', "1'b1", "1'B1"):
        return True
    raise ValueError('Only Boolean literals are supported')


def _compile(tree, names):
    kind = tree['kind']
    if kind == 'ref':
        name = tree['text']
        names.add(name)
        return lambda env: env[name]
    if kind == 'literal':
        value = _literal(tree['text'])
        return lambda env: value
    if kind == 'group':
        return _compile(tree['operand'], names)
    if kind == 'not':
        child = _compile(tree['operand'], names)
        return lambda env: not child(env)
    if kind in ('and', 'or', 'eq', 'ne'):
        left, right = _compile(tree['left'], names), _compile(tree['right'], names)
        if kind == 'and':
            return lambda env: left(env) and right(env)
        if kind == 'or':
            return lambda env: left(env) or right(env)
        if kind == 'eq':
            return lambda env: left(env) == right(env)
        return lambda env: left(env) != right(env)
    raise ValueError('Unsupported Boolean expression')


def check_assignment(condition, expected, source):
    """Check an exact continuous assignment under the stated guard."""
    outcome = parse_expected(expected)
    assignment = re.fullmatch(r"\s*assign\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*;\s*",
                              source, re.DOTALL)
    def unknown(reason):
        return dict(status='unknown', reason=reason, assumption='same-name independent one-bit two-state inputs')
    if not assignment or outcome['kind'] != 'observed_equality':
        return unknown('Simple assignment and observed equality required')
    if assignment[1] != outcome['target']['text']:
        return unknown('Assignment target differs from observed signal')
    try:
        wanted = _literal(outcome['value']['text'])
        names = set()
        guard = _compile(parse_condition(condition), names)
        actual = _compile(parse_condition(assignment[2]), names)
        if len(names) > 8 or assignment[1] in names:
            return unknown('Variable budget exceeded or target referenced')
        checked = 0
        ordered = sorted(names)
        for values in product((False, True), repeat=len(ordered)):
            env = dict(zip(ordered, values))
            if not guard(env):
                continue
            checked += 1
            value = actual(env)
            if value != wanted:
                return dict(status='counterexample_two_state', inputs={k: int(v) for k, v in env.items()},
                            actual=int(value), expected=int(wanted),
                            assumption='same-name independent one-bit two-state inputs')
        if not checked:
            return unknown('Guard is unsatisfiable under the stated assumptions')
        return dict(status='consistent_two_state', checked=checked,
                    assumption='same-name independent one-bit two-state inputs')
    except ValueError as error:
        return unknown(str(error))
