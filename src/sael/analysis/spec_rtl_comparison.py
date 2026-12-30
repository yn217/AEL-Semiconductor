"""EXT-104 candidate: four-state forward comparison for fixed continuous-assignment RTL.

Statuses: scoped_match / diff_candidate / unknown (assumption shortage) /
not_applicable. Not SV equivalence; a match holds only under the reported scope.
Mappings require explicit approval; nothing is inferred from RTL.
"""
import re
import json
from hashlib import sha256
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


def comparison_scope_digest(scope):
    return sha256(json.dumps(scope, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def compare_acceptance(acceptance, rtl_source, mapping=None, signal_widths=None, *, scope=None):
    """Compare only explicitly mapped scalar signals within a versioned candidate scope."""
    mapping = {} if mapping is None else mapping
    base = dict(acceptanceId=acceptance['id'], scope=SCOPE, direction='forward', limitations=[
        'not full SV equivalence', 'independent acceptance review not performed'])

    def result(status, reason, **extra):
        return dict(base, status=status, reason=reason, **extra)

    outcome = parse_expected(acceptance['expected'])
    if outcome['kind'] != 'observed_equality':
        return result('not_applicable', 'expected outcome is not a single observed equality')
    timing = acceptance.get('timing')
    sample = re.fullmatch(r'sample\[([A-Za-z_][A-Za-z0-9_]*)\]', timing) if isinstance(timing, str) else None
    if not sample:
        return result('unknown', 'only an explicit sampled clock is supported')
    if (not isinstance(scope, dict) or not all(isinstance(scope.get(k), str) and scope[k]
            for k in ('specDigest', 'rtlDigest', 'module', 'profile'))
            or not re.fullmatch('[a-f0-9]{64}', scope['specDigest'])
            or scope['rtlDigest'] != sha256(rtl_source.encode('utf8')).hexdigest()):
        return result('unknown', 'versioned specification and RTL scope required')
    modules = re.findall(r'\bmodule\s+([A-Za-z_][A-Za-z0-9_]*)', _code_only(rtl_source))
    if modules != [scope['module']]:
        return result('unknown', 'module scope not established')
    digest = comparison_scope_digest(scope)
    base['scopeEvidence'] = dict(scope, scopeDigest=digest)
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
        refs = entry.get('sourceRefs')
        if (entry.get('scopeDigest') != digest or not isinstance(refs, (list, tuple)) or not refs
                or not all(isinstance(ref, str) and ref for ref in refs)):
            return result('unknown', 'mapping evidence missing or stale')
        if not isinstance(entry.get('rtl'), str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', entry['rtl']):
            return result('unknown', 'invalid RTL signal mapping')
        if entry['rtl'] in rename.values() and rename.get(name) != entry['rtl']:
            return result('unknown', 'multiple specification signals map to the same RTL signal')
        rename[name] = entry['rtl']
    try:
        spec_names = _references(parse_condition(acceptance['condition'])) | {spec_target}
    except (ValueError, TypeError):
        return result('unknown', 'unsupported expression')
    if not spec_names <= rename.keys():
        return result('unknown', 'explicit signal mapping required')
    target = rename[spec_target]
    # This checker has no elaboration or module-selection context. Preprocessor
    # expansion and generated scopes cannot safely be interpreted as plain text.
    if _prepare_syntax(rtl_source.encode('utf8')) is None:
        return result('unknown', 'preprocessing is required for this RTL')
    code = _code_only(rtl_source)
    if len(re.findall(r'\bmodule\b', code)) > 1 or re.search(r'\bgenerate\b', code):
        return result('unknown', 'multiple modules or generated scopes require explicit elaboration')
    drivers = re.findall(r'\bassign\s+%s\s*=\s*[^;]+;' % re.escape(target), code)
    if not drivers:
        if re.search(r'\b%s\s*<=' % re.escape(target), code):
            return result('not_applicable', 'target %s has no continuous assignment' % target)
        return result('unknown', 'target %s has no established driver' % target)
    if len(drivers) > 1:
        return result('unknown', 'multiple continuous drivers for %s' % target)
    # Only accept an unconditional module-level assignment. An implicit
    # generate may have no `generate` keyword, and procedural writes are
    # outside this checker's elaboration scope.
    assignment = re.search(r'\bassign\s+%s\s*=\s*[^;]+;' % re.escape(target), code)
    prefix = code[:assignment.start()].rstrip()
    nesting = len(re.findall(r'\bbegin\b', prefix)) - len(re.findall(r'\bend\b', prefix))
    if not prefix.endswith(';') or nesting or len(re.findall(
            r'\b%s\s*(?:\[[^\]]*\]\s*)*(?:<=|=(?!=))' % re.escape(target), code)) != 1:
        return result('unknown', 'conditional or additional drivers require elaboration')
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
    # Caller widths are assumptions until matched to explicit scalar declarations.
    # Packed, implicit, typedef and parameterized declarations need elaboration.
    declared = set(re.findall(r'\b(?:logic|wire|bit|reg)\s+(?:signed\s+|unsigned\s+)?'
                              r'([A-Za-z_][A-Za-z0-9_]*)\s*(?=[,;)=])', code))
    if not names <= declared:
        return result('unknown', 'RTL scalar declarations could not be established')
    clock = sample[1]
    if clock not in declared or not re.search(
            r'@\s*\(\s*(?:posedge|negedge)\s+' + re.escape(clock) + r'\b', code):
        return result('unknown', 'sampling clock is not established in the RTL')
    base['sampling'] = dict(clock=clock, phase='sample', edge='not_compared')
    two = check_assignment(condition, expected, drivers[0], signal_widths=signal_widths)
    four = check_four_state(condition, expected, drivers[0], signal_widths=signal_widths)
    detail = dict(twoState=two, fourState=four, rtlTarget=target)
    if 'counterexample' in two['status'] or four['status'] == 'counterexample_four_state':
        return result('diff_candidate', 'counterexample found within scope', **detail)
    if two['status'] == 'consistent_two_state' and four['status'] == 'consistent_when_guard_true':
        return result('scoped_match', 'no counterexample within scope', **detail)
    return result('unknown', two.get('reason') or four.get('reason') or 'checks inconclusive', **detail)
