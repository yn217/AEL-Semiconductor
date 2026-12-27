"""Bounded two-state check of simple combinational candidates.

Assumes identically named references denote the same one-bit input. This is
not SV equivalence, elaboration, timing verification or approval.
"""
from itertools import product
import re
from spec_expression import parse_condition, parse_expected


def assignment_source(quote, form):
    """Normalize only an expression identified as continuous by the syntax index.

    The caller retains the original span for display. Procedural expressions
    remain unchanged and are rejected by the combinational checker.
    """
    return 'assign ' + quote.strip() + ';' if form == 'continuous_expression' else quote


def check_hypothetical_assignment(condition, expected, quote, form, four_state=False, signal_widths=None):
    """Compare a candidate output under an explicit, unapproved target mapping."""
    outcome = parse_expected(expected)
    source = assignment_source(quote, form)
    assignment = re.fullmatch(r"\s*assign\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*;\s*",
                              source, re.DOTALL)
    if (form not in ('continuous_statement', 'continuous_expression') or not assignment
            or outcome['kind'] != 'observed_equality'):
        return dict(status='unknown', reason='Simple continuous assignment and observed equality required')
    target = outcome['target']['text']
    hypothetical = assignment[1] + '=' + outcome['value']['text']
    result = check_assignment(condition, hypothetical, source, signal_widths=signal_widths)
    result['assumedTarget'] = dict(spec=target, rtl=assignment[1])
    if four_state and result['status'] in ('consistent_two_state', 'unknown'):
        result['fourState'] = check_four_state(condition, hypothetical, source, signal_widths=signal_widths)
    return result


def _literal(text):
    if text in ('0', "1'b0", "1'B0"):
        return False
    if text in ('1', "1'b1", "1'B1"):
        return True
    raise ValueError('Only Boolean literals are supported')


def _four_literal(text):
    if re.fullmatch(r"1'[bB][xXzZ]", text):
        return text[-1].lower()
    return '1' if _literal(text) else '0'


def _spec_condition(condition):
    """Specification conditions have no bitwise operators (docs/90 §8.1); RTL expressions keep them."""
    tree = parse_condition(condition)
    def bitwise(node):
        return (node['kind'] in ('bit_and', 'bit_or', 'bit_xor', 'bit_not')
                or any(bitwise(node[key]) for key in ('left', 'right', 'operand') if key in node)
                or any(bitwise(arg) for arg in node.get('args', [])))
    if bitwise(tree):
        raise ValueError('Bitwise operator in a specification condition is a later extension')
    return tree


def _check_bitwise_width(tree):
    # Unsized SV literals have context-dependent width. Reject them inside
    # bitwise expressions until width propagation is available.
    def unsized(node):
        return (node['kind'] == 'literal' and "'" not in node['text']
                or any(unsized(node[key]) for key in ('left', 'right', 'operand') if key in node))
    if tree['kind'] in ('bit_not', 'bit_and', 'bit_or', 'bit_xor') and unsized(tree):
        raise ValueError('Unsized literal in bitwise expression')


def _compile(tree, names):
    _check_bitwise_width(tree)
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
    if kind in ('not', 'bit_not'):
        child = _compile(tree['operand'], names)
        return lambda env: not child(env)
    if kind in ('and', 'or', 'bit_and', 'bit_or', 'bit_xor', 'eq', 'ne', 'case_eq', 'case_ne'):
        left, right = _compile(tree['left'], names), _compile(tree['right'], names)
        if kind in ('and', 'bit_and'):
            return lambda env: left(env) and right(env)
        if kind in ('or', 'bit_or'):
            return lambda env: left(env) or right(env)
        if kind in ('eq', 'case_eq'):
            return lambda env: left(env) == right(env)
        return lambda env: left(env) != right(env)
    raise ValueError('Unsupported Boolean expression')


def _width_issue(names, target, signal_widths):
    widths = signal_widths or {}
    return sorted(name for name in names | {target} if name in widths and widths[name] != 1)


def check_assignment(condition, expected, source, *, signal_widths=None):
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
        guard = _compile(_spec_condition(condition), names)
        actual = _compile(parse_condition(assignment[2]), names)
        if _width_issue(names, assignment[1], signal_widths):
            return unknown('Non-scalar or unresolved declared port width')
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


def _logical(value):
    return value if value in ('0', '1') else 'x'


def _four_compile(tree, names):
    _check_bitwise_width(tree)
    kind = tree['kind']
    if kind == 'ref':
        name = tree['text']
        names.add(name)
        return lambda env: env[name]
    if kind == 'literal':
        value = _four_literal(tree['text'])
        return lambda env: value
    if kind == 'group':
        return _four_compile(tree['operand'], names)
    if kind in ('not', 'bit_not'):
        child = _four_compile(tree['operand'], names)
        return lambda env: {'0': '1', '1': '0', 'x': 'x', 'z': 'x'}[child(env)]
    if kind not in ('and', 'or', 'bit_and', 'bit_or', 'bit_xor', 'eq', 'ne', 'case_eq', 'case_ne'):
        raise ValueError('Unsupported four-state expression')
    left, right = _four_compile(tree['left'], names), _four_compile(tree['right'], names)
    def evaluate(env):
        if kind in ('case_eq', 'case_ne'):
            equal = left(env) == right(env)
            return str(int(equal if kind == 'case_eq' else not equal))
        a, b = _logical(left(env)), _logical(right(env))
        if kind in ('and', 'bit_and'):
            return '0' if '0' in (a, b) else '1' if a == b == '1' else 'x'
        if kind in ('or', 'bit_or'):
            return '1' if '1' in (a, b) else '0' if a == b == '0' else 'x'
        if 'x' in (a, b):
            return 'x'
        if kind == 'bit_xor':
            return str(int(a != b))
        return str(int((a == b) if kind == 'eq' else (a != b)))
    return evaluate


def check_four_state(condition, expected, source, *, signal_widths=None):
    """Explore one-bit 0/1/X/Z inputs when the guard evaluates to true."""
    outcome = parse_expected(expected)
    assignment = re.fullmatch(r"\s*assign\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*;\s*",
                              source, re.DOTALL)
    def unknown(reason):
        return dict(status='unknown', reason=reason)
    if not assignment or outcome['kind'] != 'observed_equality' or assignment[1] != outcome['target']['text']:
        return unknown('Simple matching assignment required')
    try:
        wanted = _four_literal(outcome['value']['text'])
        names = set()
        guard = _four_compile(_spec_condition(condition), names)
        actual = _four_compile(parse_condition(assignment[2]), names)
        if _width_issue(names, assignment[1], signal_widths):
            return unknown('Non-scalar or unresolved declared port width')
        if len(names) > 6 or assignment[1] in names:
            return unknown('Four-state variable budget exceeded or target referenced')
        ordered = sorted(names)
        checked = ambiguous = 0
        for values in product('01xz', repeat=len(ordered)):
            env = dict(zip(ordered, values))
            active = _logical(guard(env))
            if active == 'x':
                ambiguous += 1
            if active != '1':
                continue
            checked += 1
            value = actual(env)
            if value != wanted:
                return dict(status='counterexample_four_state', inputs=env, actual=value, expected=wanted)
        if not checked:
            return unknown('No definitely true guard')
        return dict(status='consistent_when_guard_true', checked=checked, unknownGuards=ambiguous)
    except ValueError as error:
        return unknown(str(error))
