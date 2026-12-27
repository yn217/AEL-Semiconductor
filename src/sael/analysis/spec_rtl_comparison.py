"""EXT-104 candidate: four-state forward comparison for fixed continuous-assignment RTL.

Statuses: scoped_match / diff_candidate / unknown (assumption shortage) /
not_applicable. Not SV equivalence; a match holds only under the reported scope.
Mappings require explicit approval; nothing is inferred from RTL.
"""
import re
from boolean_trace_check import check_assignment, check_four_state
from spec_expression import parse_condition, parse_expected
from sv_adapter import _prepare_syntax

SCOPE = 'same-name independent one-bit inputs; two-state and four-state exhaustive; combinational only'


_NON_CODE = re.compile(
    r'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|'
    r'"(?:\\[\s\S]|[^"\\])*(?:"|\Z)|\\[^\s]+'
)


def _code_only(source):
    """Mask comments, strings and escaped identifiers before looking for drivers."""
    return _NON_CODE.sub(lambda match: re.sub(r'[^\r\n]', ' ', match.group()), source)


def _rename(text, mapping):
    return re.sub(r'[A-Za-z_][A-Za-z0-9_]*',
                  lambda m: mapping.get(m.group(), m.group()), text)


def _references(tree):
    if tree.get('kind') == 'ref':
        return {tree['text']}
    refs = set()
    for key in ('left', 'right', 'operand'):
        if isinstance(tree.get(key), dict):
            refs.update(_references(tree[key]))
    for arg in tree.get('args', []):
        refs.update(_references(arg))
    return refs


def compare_acceptance(acceptance, rtl_source, mapping=None, signal_widths=None):
    """mapping: {specName: {'rtl': name, 'approved': bool}}; unapproved entries yield unknown."""
    mapping = mapping or {}
    base = dict(acceptanceId=acceptance['id'], scope=SCOPE, direction='forward', limitations=[
        'not full SV equivalence', 'independent acceptance review not performed'])

    def result(status, reason, **extra):
        return dict(base, status=status, reason=reason, **extra)

    outcome = parse_expected(acceptance['expected'])
    if outcome['kind'] != 'observed_equality':
        return result('not_applicable', 'expected outcome is not a single observed equality')
    spec_target = outcome['target']['text']
    rename = {}
    if not isinstance(mapping, dict):
        return result('unknown', 'signal mapping must be an object')
    for name, entry in mapping.items():
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name)
                or not isinstance(entry, dict)):
            return result('unknown', 'invalid signal mapping')
        if entry.get('approved') is not True:
            if re.search(r'\b%s\b' % re.escape(name), acceptance['condition'] + ' ' + acceptance['expected']):
                return result('unknown', 'mapping for %s is not approved' % name)
            continue
        if not isinstance(entry.get('rtl'), str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', entry['rtl']):
            return result('unknown', 'invalid RTL signal mapping')
        if entry['rtl'] in rename.values() and rename.get(name) != entry['rtl']:
            return result('unknown', 'multiple specification signals map to the same RTL signal')
        rename[name] = entry['rtl']
    target = rename.get(spec_target, spec_target)
    # This checker has no elaboration or module-selection context. Preprocessor
    # expansion and generated scopes cannot safely be interpreted as plain text.
    if _prepare_syntax(rtl_source.encode('utf8')) is None:
        return result('unknown', 'preprocessing is required for this RTL')
    code = _code_only(rtl_source)
    if len(re.findall(r'\bmodule\b', code)) > 1 or re.search(r'\bgenerate\b', code):
        return result('unknown', 'multiple modules or generated scopes require explicit elaboration')
    drivers = re.findall(r'\bassign\s+%s\s*=\s*[^;]+;' % re.escape(target), code)
    if not drivers:
        if re.search(r'\b%s\b' % re.escape(target), code):
            return result('not_applicable', 'target %s has no continuous assignment' % target)
        return result('unknown', 'target %s not found in RTL; mapping assumption missing' % target)
    if len(drivers) > 1:
        return result('unknown', 'multiple continuous drivers for %s' % target)
    condition = _rename(acceptance['condition'], rename)
    expected = _rename(acceptance['expected'], rename)
    rhs = re.fullmatch(r'\s*assign\s+\w+\s*=\s*(.+?);\s*', drivers[0], re.DOTALL)
    try:
        names = _references(parse_condition(condition)) | _references(parse_condition(rhs[1])) | {target}
    except (ValueError, TypeError):
        return result('unknown', 'unsupported expression')
    if not isinstance(signal_widths, dict) or any(type(signal_widths.get(n)) is not int
                                                  or signal_widths[n] != 1 for n in names):
        return result('unknown', 'scalar widths must be established for every compared signal')
    two = check_assignment(condition, expected, drivers[0], signal_widths=signal_widths)
    four = check_four_state(condition, expected, drivers[0], signal_widths=signal_widths)
    detail = dict(twoState=two, fourState=four, rtlTarget=target)
    if 'counterexample' in two['status'] or four['status'] == 'counterexample_four_state':
        return result('diff_candidate', 'counterexample found within scope', **detail)
    if two['status'] == 'consistent_two_state' and four['status'] == 'consistent_when_guard_true':
        return result('scoped_match', 'no counterexample within scope', **detail)
    return result('unknown', two.get('reason') or four.get('reason') or 'checks inconclusive', **detail)
