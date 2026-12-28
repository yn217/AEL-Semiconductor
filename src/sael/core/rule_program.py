"""Static checker for the RuleProgram wrapper (docs/semiconductor-rule-dsl-contract.md).

Stages run in the contract order parse -> bind -> typecheck -> capability and
report diagnostics only; nothing is evaluated and no code is executed.
The typeRef shape {kind: Bool|UInt|Bits, width} is a fixture-level assumption:
the contract does not define the typeRef encoding.
"""
import json
import re

from spec_expression import parse_condition

KINDS = ('invariant', 'forbid_event', 'hold', 'transition')
PHASES = ('pre_sample', 'sampled', 'post_update')
FIELDS = ('version', 'ruleId', 'profileId', 'componentRef', 'domainRef', 'kind',
          'condition', 'assertion', 'bindings')
ALIAS = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
BOOL = ('Bool',)
UINT = ('UInt',)
LIT = ('IntLiteral',)
MAX_BITS = 4096
MAX_INTEGER_DIGITS = 1024
ID_FIELDS = ('ruleId', 'profileId', 'componentRef', 'domainRef')
BOOL_LITERALS = ('true', 'false')
UNSUPPORTED_KINDS = {'call': 'function call', 'neg': 'unary minus', 'mul': '*', 'div': '/', 'mod': '%',
                     'bit_and': '&', 'bit_or': '|', 'bit_xor': '^'}


class _DuplicateKey(ValueError):
    pass


def _diag(stage, code, message, **extra):
    return dict(stage=stage, code=code, message=message, **extra)


def _type_of(type_ref):
    if not isinstance(type_ref, dict):
        return None
    kind = type_ref.get('kind')
    if kind in ('Bool', 'UInt') and 'width' not in type_ref:
        return (kind,)
    width = type_ref.get('width')
    signedness = type_ref.get('signedness', 'unsigned')
    if kind == 'Bits' and type(width) is int and 0 < width <= MAX_BITS and signedness in ('signed', 'unsigned'):
        return ('Bits', width, signedness)
    return None


def _show(t):
    if len(t) == 1:
        return t[0]
    return '%s[%s]' % (t[0], ','.join(str(part) for part in t[1:]))


def _literal_type(text):
    if "'" in text:
        width, rest = text.split("'", 1)
        return ('Bits', int(width), 'signed' if rest[:1] in ('s', 'S') else 'unsigned')
    return ('IntLiteral',)


def _literal_limit(text):
    if "'" in text:
        width = text.split("'", 1)[0]
        if len(width) > 4 or int(width) > MAX_BITS:
            return 'limit', 'Literal width exceeds the Bits width budget'
        if int(width) == 0:
            return 'invalid_literal', 'Literal width must be positive'
    elif len(text) > MAX_INTEGER_DIGITS:
        return 'limit', 'Integer literal exceeds digit budget'
    return None


def _children(tree):
    return [tree[key] for key in ('left', 'right', 'operand') if key in tree] + tree.get('args', [])


def _unsupported(tree):
    """Return the first construct outside the RuleProgram subset as (name, node), or None."""
    if tree['kind'] == 'literal' and tree['text'].startswith('-'):
        return 'unary minus', tree
    if tree['kind'] in UNSUPPORTED_KINDS:
        return UNSUPPORTED_KINDS[tree['kind']], tree
    for child in _children(tree):
        found = _unsupported(child)
        if found:
            return found
    return None


def _collect_refs(tree, out):
    if tree['kind'] == 'ref' and tree['text'] not in BOOL_LITERALS:
        out.append(tree)
    for child in _children(tree):
        _collect_refs(child, out)


def _check(tree, types, diags):
    """Return the inferred type, or None after reporting a diagnostic."""
    kind = tree['kind']
    span = dict(startByte=tree['startByte'], endByte=tree['endByte'])
    if kind == 'ref':
        return BOOL if tree['text'] in BOOL_LITERALS else types.get(tree['text'])
    if kind == 'literal':
        limit = _literal_limit(tree['text'])
        if limit:
            diags.append(_diag('typecheck', limit[0], limit[1], **span))
            return None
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
    elif kind in ('add', 'sub'):
        ok = {left, right} <= {UINT, LIT}
        result = UINT if UINT in (left, right) else LIT
    elif kind in ('case_eq', 'case_ne'):
        ok, result = left[0] == 'Bits' and left == right, BOOL
    else:
        if kind in ('lt', 'le', 'gt', 'ge'):
            ok = {left, right} <= {UINT, LIT}
        else:
            ok = left == right or {left, right} == {LIT, UINT}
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
    for field in ID_FIELDS:
        if field in program and (not isinstance(program[field], str) or not program[field]):
            diags.append(_diag('parse', 'invalid_wrapper', field + ' must be non-empty text', field=field))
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
        tree = parse_condition(program[field])
        if tree['kind'] == 'unknown':
            diags.append(_diag('parse', tree['code'], tree['reason'], field=field,
                               span=tree.get('diagnosticSpan')))
            continue
        found = _unsupported(tree)
        if found:
            name, node = found
            diags.append(_diag('parse', 'unsupported_operator', 'Unsupported in RuleProgram: ' + name, field=field,
                               span=dict(startByte=node['startByte'], endByte=node['endByte'])))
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
        if not isinstance(alias, str) or not ALIAS.fullmatch(alias) or not alias.isascii() or alias in BOOL_LITERALS:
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


def check_rule_program_json(text):
    """Check raw JSON text; duplicate object keys are rejected before the wrapper is read."""
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise _DuplicateKey(key)
            obj[key] = value
        return obj

    try:
        program = json.loads(text, object_pairs_hook=pairs)
    except _DuplicateKey as error:
        return dict(status='rejected', stage='parse',
                    diagnostics=[_diag('parse', 'duplicate_key', 'Duplicate key: %s' % error.args[0])])
    except RecursionError:
        return dict(status='rejected', stage='parse',
                    diagnostics=[_diag('parse', 'limit', 'JSON nesting exceeds the parser budget')])
    except ValueError:
        return dict(status='rejected', stage='parse',
                    diagnostics=[_diag('parse', 'invalid_json', 'RuleProgram is not valid JSON')])
    return check_rule_program(program)
