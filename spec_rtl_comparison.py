"""EXT-104 candidate: four-state forward comparison for fixed continuous-assignment RTL.

Statuses: scoped_match / diff_candidate / unknown (assumption shortage) /
not_applicable. Not SV equivalence; a match holds only under the reported scope.
Mappings require explicit approval; nothing is inferred from RTL.
"""
import re
from boolean_trace_check import check_assignment, check_four_state
from spec_expression import parse_expected

SCOPE = 'same-name independent one-bit inputs; two-state and four-state exhaustive; combinational only'


def _strip_comments(source):
    return re.sub(r'//[^\n]*|/\*.*?\*/', ' ', source, flags=re.DOTALL)


def _rename(text, mapping):
    return re.sub(r'[A-Za-z_][A-Za-z0-9_]*',
                  lambda m: mapping.get(m.group(), m.group()), text)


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
    for name, entry in mapping.items():
        if not entry.get('approved'):
            if re.search(r'\b%s\b' % re.escape(name), acceptance['condition'] + ' ' + acceptance['expected']):
                return result('unknown', 'mapping for %s is not approved' % name)
            continue
        rename[name] = entry['rtl']
    target = rename.get(spec_target, spec_target)
    code = _strip_comments(rtl_source)
    drivers = re.findall(r'\bassign\s+%s\s*=\s*[^;]+;' % re.escape(target), code)
    if not drivers:
        if re.search(r'\b%s\b' % re.escape(target), code):
            return result('not_applicable', 'target %s has no continuous assignment' % target)
        return result('unknown', 'target %s not found in RTL; mapping assumption missing' % target)
    if len(drivers) > 1:
        return result('unknown', 'multiple continuous drivers for %s' % target)
    condition = _rename(acceptance['condition'], rename)
    expected = _rename(acceptance['expected'], rename)
    two = check_assignment(condition, expected, drivers[0], signal_widths=signal_widths)
    four = check_four_state(condition, expected, drivers[0], signal_widths=signal_widths)
    detail = dict(twoState=two, fourState=four, rtlTarget=target)
    if 'counterexample' in two['status'] or four['status'] == 'counterexample_four_state':
        return result('diff_candidate', 'counterexample found within scope', **detail)
    if two['status'] == 'consistent_two_state' and four['status'] == 'consistent_when_guard_true':
        return result('scoped_match', 'no counterexample within scope', **detail)
    return result('unknown', two.get('reason') or four.get('reason') or 'checks inconclusive', **detail)
