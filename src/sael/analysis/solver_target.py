"""Target gate for the bounded solver (docs/91 §8.1).

Only two-state Bool, finite-width known Bits and Int expressions with comparisons / ! / && / || are
accepted. Anything else is reported as unsupported or unknown; it is never coerced to a Boolean.
This is a gate in front of bounded_solver, not a solver and not a choice of solver product.
"""
from bounded_solver import KINDS, solve
from spec_expression import parse_condition

SUPPORTED_NODES = frozenset(('ref', 'literal', 'group', 'not', 'and', 'or', 'eq', 'ne', 'lt', 'le', 'gt', 'ge'))
MAX_BITS_WIDTH = 16
_MAX_NODES = 2000


def _issue(code, status, detail):
    return dict(code=code, status=status, detail=detail)


def classify_variable(variable):
    """Return a list of issues for one declared domain; empty means in scope."""
    kind = variable.get('type') if isinstance(variable, dict) else None
    if isinstance(variable, dict) and kind in ('Bool', 'Int', 'Bits'):
        if 'reviewState' in variable and variable['reviewState'] != 'approved':
            return [_issue('UNAPPROVED_VARIABLE', 'unknown', 'variable declaration is not approved')]
        state = variable.get('state', 'two')
        if (type(state) not in (str, int) or state not in ('two', '2', 2)
                or variable.get('fourState', False) is not False):
            return [_issue('FOUR_STATE', 'unsupported', 'only two-state declarations are supported')]
    if kind == 'Bool':
        return []
    if kind == 'Int':
        low, high = variable.get('min'), variable.get('max')
        if type(low) is int and type(high) is int and low <= high:
            return []
        return [_issue('INT_RANGE_UNKNOWN', 'unknown', 'Int needs finite integer min <= max')]
    if kind == 'Bits':
        if 'signed' in variable and type(variable['signed']) is not bool:
            return [_issue('SIGNEDNESS_UNKNOWN', 'unknown', 'Bits signedness must be boolean')]
        width = variable.get('width')
        if type(width) is not int or width < 1:
            return [_issue('WIDTH_UNKNOWN', 'unknown', 'Bits needs a known positive width')]
        if width > MAX_BITS_WIDTH:
            return [_issue('WIDTH_UNSUPPORTED', 'unsupported', f'width {width} exceeds {MAX_BITS_WIDTH}')]
        return []
    if kind in ('FourState', 'Logic', 'Real', 'String'):
        return [_issue('FOUR_STATE' if kind in ('FourState', 'Logic') else 'TYPE_UNSUPPORTED', 'unsupported',
                       f'type {kind} is outside the initial target')]
    return [_issue('TYPE_UNKNOWN', 'unknown', f'variable type {kind!r} is not declared')]


def classify_expression(text, variables):
    """Return dict(status, issues) with status supported/unsupported/unknown for one expression."""
    issues, seen = [], [0]

    def walk(node):
        seen[0] += 1
        if seen[0] > _MAX_NODES:
            issues.append(_issue('AST_LIMIT', 'unknown', 'expression exceeds the classification budget'))
            return
        kind = node['kind']
        if kind == 'unknown':
            source = node.get('text', '')
            code = 'DYNAMIC_FUNCTION' if '$' in source or '(' in source else 'UNSUPPORTED_OPERATION'
            issues.append(_issue(code, 'unsupported', source[:80]))
            return
        if kind == 'call':
            issues.append(_issue('DYNAMIC_FUNCTION', 'unsupported', node['name']))
            return
        if kind not in SUPPORTED_NODES:
            issues.append(_issue('UNSUPPORTED_OPERATION', 'unsupported', kind))
            return
        if kind == 'literal':
            body = node['text'].split("'", 1)[-1] if "'" in node['text'] else ''
            if any(c in body[1:] for c in 'xXzZ?'):
                issues.append(_issue('FOUR_STATE', 'unsupported', node['text']))
        elif kind == 'ref' and node['text'] not in variables:
            issues.append(_issue('UNDECLARED_REFERENCE', 'unknown', node['text']))
        for key in ('left', 'right', 'operand'):
            if key in node:
                walk(node[key])

    try:
        walk(parse_condition(text))
    except (ValueError, TypeError, KeyError) as exc:
        issues = [_issue('PARSE_FAILED', 'unknown', str(exc)[:80])]
    order = ('unsupported', 'unknown')
    status = next((s for s in order if any(i['status'] == s for i in issues)), 'supported')
    return dict(status=status, issues=issues)


def classify_task(task):
    """Classify every domain and expression of a bounded_solver task. Unapproved assumptions are excluded."""
    variables = task.get('variables') or {}
    issues = []
    for name, variable in sorted(variables.items()):
        issues += [dict(i, where=f'variable:{name}') for i in classify_variable(variable)]
    approved = [a for a in task.get('assumptions', []) if a.get('reviewState') == 'approved']
    expressions = [('domain', t) for t in task.get('domain', [])]
    expressions += [(f"assumption:{a.get('id')}", a.get('expr', '')) for a in approved]
    expressions += [(f'query:{i}', t) for i, t in enumerate(task.get('queries', []))]
    for where, text in expressions:
        issues += [dict(i, where=where) for i in classify_expression(text, variables)['issues']]
    status = next((s for s in ('unsupported', 'unknown') if any(i['status'] == s for i in issues)), 'supported')
    return dict(status=status, issues=issues,
                excludedAssumptions=[a.get('id') for a in task.get('assumptions', []) if a not in approved])


def solve_in_scope(task):
    """Run bounded_solver only for in-scope tasks; otherwise return a non-decision, never sat/unsat."""
    if task.get('kind') not in KINDS:
        raise ValueError('Unknown task kind')
    target = classify_task(task)
    if target['status'] == 'supported':
        return solve(task)
    return dict(taskId=task.get('id'), kind=task['kind'], status=target['status'], scope='bounded',
                assumptionStatus='unknown', witness=None, diagnostics=target['issues'])
