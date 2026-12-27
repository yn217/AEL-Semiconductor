"""Static checker for the RuleProgram wrapper (docs/semiconductor-rule-dsl-contract.md).

Stages run in the contract order parse -> bind -> typecheck -> capability and
report diagnostics only; nothing is evaluated and no code is executed.
The typeRef shape {kind: Bool|UInt|Bits, width} is a fixture-level assumption:
the contract does not define the typeRef encoding.
"""
import re

from spec_expression import parse_condition

KINDS = ('invariant', 'forbid_event', 'hold', 'transition')
PHASES = ('pre_sample', 'sampled', 'post_update')
FIELDS = ('version', 'ruleId', 'profileId', 'componentRef', 'domainRef', 'kind',
          'condition', 'assertion', 'bindings')
ALIAS = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
BOOL = ('Bool',)
MAX_BITS = 4096


def _diag(stage, code, message, **extra):
    return dict(stage=stage, code=code, message=message, **extra)


def _type_of(type_ref):
    if not isinstance(type_ref, dict):
        return None
    kind = type_ref.get('kind')
    if kind in ('Bool', 'UInt') and 'width' not in type_ref:
        return (kind,)
    width = type_ref.get('width')
    if kind == 'Bits' and type(width) is int and 0 < width <= MAX_BITS:
        return ('Bits', width)
    return None


def _show(t):
    return t[0] if len(t) == 1 else '%s[%d]' % t


def _literal_type(text):
    if "'" in text:
        return ('Bits', int(text.split("'", 1)[0]))
    return ('IntLiteral',)


def _collect_refs(tree, out):
    if tree['kind'] == 'ref':
        out.append(tree)
    for key in ('left', 'right', 'operand'):
        if key in tree:
            _collect_refs(tree[key], out)


def _check(tree, types, diags):
    """Return the inferred type, or None after reporting a diagnostic."""
    kind = tree['kind']
    span = dict(startByte=tree['startByte'], endByte=tree['endByte'])
    if kind == 'ref':
        return types.get(tree['text'])
    if kind == 'literal':
        return _literal_type(tree['text'])
    if kind == 'group':
        return _check(tree['operand'], types, diags)
    if kind in ('not', 'bit_not'):
        operand = _check(tree['operand'], types, diags)
        wanted = BOOL if kind == 'not' else None
        if operand is None:
            return None
        if (kind == 'not' and operand != BOOL) or (kind == 'bit_not' and operand[0] != 'Bits'):
            diags.append(_diag('typecheck', 'type_mismatch', '%s cannot take %s' % (kind, _show(operand)), **span))
            return None
        return wanted or operand
    left = _check(tree['left'], types, diags)
    right = _check(tree['right'], types, diags)
    if left is None or right is None:
        return None
    if kind in ('and', 'or'):
        ok, result = left == BOOL and right == BOOL, BOOL
    elif kind in ('bit_and', 'bit_or', 'bit_xor'):
        ok, result = left[0] == 'Bits' and left == right, left
    elif kind in ('case_eq', 'case_ne'):
        ok, result = left[0] == 'Bits' and left == right, BOOL
    else:
        lit = ('IntLiteral',)
        ok = left == right or {left, right} == {lit, ('UInt',)}
        if kind in ('lt', 'le', 'gt', 'ge') and BOOL in (left, right):
            ok = False
        result = BOOL
    if not ok:
        diags.append(_diag('typecheck', 'type_mismatch',
                           '%s cannot combine %s and %s' % (kind, _show(left), _show(right)), **span))
        return None
    return result


def check_rule_program(program):
    """Return dict(status, stage, diagnostics); status is 'ok' or 'rejected'."""
    diags = []

    def done():
        return dict(status='rejected' if diags else 'ok',
                    stage=diags[0]['stage'] if diags else 'capability', diagnostics=diags)

    if not isinstance(program, dict):
        diags.append(_diag('parse', 'invalid_wrapper', 'RuleProgram must be an object'))
        return done()
    for field in FIELDS:
        if field not in program:
            diags.append(_diag('parse', 'missing_field', 'Missing field: ' + field, field=field))
    if program.get('version', 'rule-1') != 'rule-1':
        diags.append(_diag('parse', 'unsupported_version', 'version must be rule-1'))
    if 'kind' in program and program['kind'] not in KINDS:
        diags.append(_diag('parse', 'unsupported_kind', 'Unsupported kind: %r' % (program['kind'],)))
    trees = {}
    for field in ('condition', 'assertion'):
        if field not in program:
            continue
        if not isinstance(program[field], str):
            diags.append(_diag('parse', 'invalid_wrapper', field + ' must be text', field=field))
            continue
        tree = parse_condition(program[field], arithmetic=False)
        if tree['kind'] == 'unknown':
            diags.append(_diag('parse', tree['code'], tree['reason'], field=field,
                               span=tree.get('diagnosticSpan')))
        else:
            trees[field] = tree
    if diags:
        return done()

    bindings = program['bindings']
    if not isinstance(bindings, dict):
        diags.append(_diag('bind', 'invalid_wrapper', 'bindings must be an object'))
        return done()
    types = {}
    for alias, binding in bindings.items():
        if not isinstance(alias, str) or not ALIAS.fullmatch(alias) or not alias.isascii():
            diags.append(_diag('bind', 'invalid_alias', 'Alias must be an ASCII identifier: %r' % alias))
            continue
        if not isinstance(binding, dict) or not all(k in binding for k in ('symbolRef', 'phase', 'cycleOffset', 'typeRef')):
            diags.append(_diag('bind', 'invalid_binding', 'Binding needs symbolRef, phase, cycleOffset, typeRef',
                               alias=alias))
            continue
        if binding['phase'] not in PHASES:
            diags.append(_diag('bind', 'invalid_phase', 'Unknown phase: %r' % (binding['phase'],), alias=alias))
        if not isinstance(binding['symbolRef'], str) or not binding['symbolRef']:
            diags.append(_diag('bind', 'invalid_binding', 'symbolRef must be non-empty text', alias=alias))
        type_ = _type_of(binding['typeRef'])
        if type_ is None:
            diags.append(_diag('bind', 'invalid_type_ref', 'Unrecognized typeRef', alias=alias))
        else:
            types[alias] = type_
    for field, tree in trees.items():
        refs = []
        _collect_refs(tree, refs)
        for ref in refs:
            if ref['text'] not in bindings:
                diags.append(_diag('bind', 'unresolved_alias', 'Unresolved alias: ' + ref['text'], field=field,
                                   span=dict(startByte=ref['startByte'], endByte=ref['endByte'])))
    if diags:
        return done()

    for field, tree in trees.items():
        result = _check(tree, types, diags)
        for d in diags:
            d.setdefault('field', field)
        if result is not None and result != BOOL:
            diags.append(_diag('typecheck', 'type_mismatch', '%s must be Bool, got %s' % (field, _show(result)),
                               field=field))
    if diags:
        return done()

    for alias, binding in bindings.items():
        if type(binding['cycleOffset']) is not int or binding['cycleOffset'] != 0:
            diags.append(_diag('capability', 'unsupported_cycle_offset',
                               'Only same-edge cycleOffset=0 is supported', alias=alias))
    return done()
