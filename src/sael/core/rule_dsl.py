"""Finite reader for the EXT-108 rule DSL wrapper (rule-1): parse, bind, typecheck only.

No evaluation, no eval/exec, no RTL-derived values. Existing spec_expression is untouched.
"""
import re

KINDS = ('invariant', 'forbid_event', 'hold', 'transition')
PHASES = ('pre_sample', 'sampled', 'post_update')
ALIAS = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
TYPE = re.compile(r"(Bool|UInt|Bits<([1-9][0-9]*)(?:,(signed|unsigned))?>)\Z")
TOKEN = re.compile(r"\s+|(?P<width>[0-9]+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+)|(?P<num>[0-9]+)"
                   r"|(?P<id>[A-Za-z_][A-Za-z0-9_]*)"
                   r"|(?P<unsup><<|>>|&&&|\|\|\|)"
                   r"|(?P<op>&&|\|\||===|!==|==|!=|<=|>=|[!~<>()+,-])"
                   r"|(?P<unsup2>[&|^*/%?:\[\]{}'=])")
LITERAL_DIGITS = {'b': '01xz?', 'o': '01234567xz?', 'd': '0123456789xz?', 'h': '0123456789abcdefxz?'}
BINARY = {'||': (1, 'or'), '&&': (2, 'and'), '==': (3, 'eq'), '!=': (3, 'ne'),
          '===': (3, 'case_eq'), '!==': (3, 'case_ne'), '<': (4, 'lt'), '<=': (4, 'le'),
          '>': (4, 'gt'), '>=': (4, 'ge'), '+': (5, 'add'), '-': (5, 'sub')}
MAX_TEXT, MAX_TOKENS, MAX_DEPTH = 4096, 256, 32
MAX_BITS, MAX_INTEGER_DIGITS = 4096, 1024


class Diagnostic(Exception):
    def __init__(self, code, message, start=0, end=0):
        super().__init__(message)
        self.code, self.start, self.end = code, start, end

    def as_dict(self):
        return dict(code=self.code, message=str(self), startByte=self.start, endByte=self.end)


def _width_literal_type(raw, start=0, end=0):
    width, literal = raw.split("'", 1)
    signed = literal[0] in 'sS'
    literal = literal[1:] if signed else literal
    base, digits = literal[0].lower(), literal[1:].lower().replace('_', '')
    if not width.strip('0') or not digits or any(d not in LITERAL_DIGITS[base] for d in digits):
        raise Diagnostic('invalid_literal', 'Invalid literal %r' % raw, start, end)
    if int(width) > MAX_BITS:
        raise Diagnostic('limit', 'Literal width exceeds the Bits width budget', start, end)
    return 'Bits<%d,%s>' % (int(width), 'signed' if signed else 'unsigned')


def _tokenize(text):
    tokens, pos = [], 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        s = len(text[:pos].encode())
        if not m:
            raise Diagnostic('unknown_token', 'Unknown token %r' % text[pos], s, len(text[:pos + 1].encode()))
        e = len(text[:m.end()].encode())
        if m.lastgroup in ('unsup', 'unsup2'):
            raise Diagnostic('unsupported_operator', 'Unsupported operator %r' % m.group(), s, e)
        if m.lastgroup == 'width':
            _width_literal_type(m.group(), s, e)
        if m.group().strip():
            tokens.append((m.group(), m.lastgroup, s, e))
            if len(tokens) > MAX_TOKENS:
                raise Diagnostic('limit', 'Token budget exceeded')
        pos = m.end()
    return tokens


def parse_expression(text):
    if not isinstance(text, str):
        raise Diagnostic('syntax', 'Expression must be text')
    if len(text) > MAX_TEXT:
        raise Diagnostic('limit', 'Expression exceeds parser budget')
    tokens, cur = _tokenize(text), [0]
    if not tokens:
        raise Diagnostic('syntax', 'Empty expression')

    def node(minimum, depth):
        if depth > MAX_DEPTH:
            raise Diagnostic('limit', 'Expression depth exceeded')
        if cur[0] >= len(tokens):
            raise Diagnostic('syntax', 'Unexpected end of expression', len(text.encode()), len(text.encode()))
        raw, kind, s, e = tokens[cur[0]]
        cur[0] += 1
        if raw in ('!', '~'):
            child = node(6, depth + 1)
            left = dict(kind='not' if raw == '!' else 'bit_not', operand=child, startByte=s, endByte=child['endByte'])
        elif raw == '-':
            raise Diagnostic('unsupported_operator', 'Unary minus is unsupported', s, e)
        elif raw == '(':
            child = node(1, depth + 1)
            if cur[0] >= len(tokens) or tokens[cur[0]][0] != ')':
                raise Diagnostic('syntax', 'Missing )', s, e)
            end = tokens[cur[0]][3]
            cur[0] += 1
            left = dict(kind='group', operand=child, startByte=s, endByte=end)
        elif kind == 'id':
            if raw in ('true', 'false'):
                left = dict(kind='bool', value=raw == 'true', startByte=s, endByte=e)
            elif cur[0] < len(tokens) and tokens[cur[0]][0] == '(':
                raise Diagnostic('unsupported_operator', 'Function call %s is unsupported' % raw, s, e)
            else:
                left = dict(kind='ref', name=raw, startByte=s, endByte=e)
        elif kind == 'width':
            left = dict(kind='bits', type=_width_literal_type(raw, s, e), startByte=s, endByte=e)
        elif kind == 'num':
            if len(raw) > MAX_INTEGER_DIGITS:
                raise Diagnostic('limit', 'Integer literal exceeds digit budget', s, e)
            left = dict(kind='int', value=int(raw), startByte=s, endByte=e)
        else:
            raise Diagnostic('syntax', 'Unexpected %r' % raw, s, e)
        while cur[0] < len(tokens) and tokens[cur[0]][0] in BINARY:
            prec, name = BINARY[tokens[cur[0]][0]]
            if prec < minimum:
                break
            cur[0] += 1
            right = node(prec + 1, depth + 1)
            left = dict(kind=name, left=left, right=right, startByte=left['startByte'], endByte=right['endByte'])
        return left

    tree = node(1, 0)
    if cur[0] != len(tokens):
        raise Diagnostic('syntax', 'Unexpected %r' % tokens[cur[0]][0], tokens[cur[0]][2], tokens[cur[0]][3])
    return tree


def _type(node, types):
    k = node['kind']
    if k == 'ref':
        if node['name'] not in types:
            raise Diagnostic('unbound_alias', 'Unbound alias %s' % node['name'], node['startByte'], node['endByte'])
        return types[node['name']]
    if k == 'bool':
        return 'Bool'
    if k == 'int':
        return 'UInt'
    if k == 'bits':
        return node['type']
    if k == 'group':
        return _type(node['operand'], types)
    if k == 'not':
        t = _type(node['operand'], types)
        if t != 'Bool':
            raise Diagnostic('type_mismatch', '! requires Bool, got %s' % t, node['startByte'], node['endByte'])
        return 'Bool'
    if k == 'bit_not':
        t = _type(node['operand'], types)
        if not t.startswith('Bits'):
            raise Diagnostic('type_mismatch', '~ requires Bits, got %s' % t, node['startByte'], node['endByte'])
        return t
    lt, rt = _type(node['left'], types), _type(node['right'], types)
    span = (node['startByte'], node['endByte'])
    if k in ('and', 'or'):
        ok = lt == rt == 'Bool'
    elif k in ('add', 'sub', 'lt', 'le', 'gt', 'ge'):
        ok = lt == rt == 'UInt'
    elif k in ('case_eq', 'case_ne'):
        ok = lt == rt and lt.startswith('Bits')
    else:
        ok = lt == rt
    if not ok:
        raise Diagnostic('type_mismatch', '%s does not accept %s, %s' % (k, lt, rt), *span)
    return 'UInt' if k in ('add', 'sub') else 'Bool'


def check_rule(program):
    """Return dict(status, diagnostics). status: accepted | rejected."""
    diags = []

    def fail(code, msg):
        diags.append(dict(code=code, message=msg, startByte=0, endByte=0))

    if not isinstance(program, dict):
        return dict(status='rejected', diagnostics=[dict(code='syntax', message='RuleProgram must be an object',
                                                         startByte=0, endByte=0)])
    if program.get('version') != 'rule-1':
        fail('unsupported_version', 'version must be rule-1')
    for key in ('ruleId', 'profileId', 'componentRef', 'domainRef'):
        if not isinstance(program.get(key), str) or not program[key]:
            fail('missing_field', key + ' is required')
    if program.get('kind') not in KINDS:
        fail('unsupported_kind', 'kind must be one of %s' % ', '.join(KINDS))
    types = {}
    bindings = program.get('bindings')
    if not isinstance(bindings, dict):
        fail('missing_field', 'bindings is required')
        bindings = {}
    for alias, b in bindings.items():
        type_ref = b.get('typeRef') if isinstance(b, dict) else None
        m = TYPE.match(type_ref) if isinstance(type_ref, str) else None
        if not isinstance(alias, str) or not ALIAS.fullmatch(alias) or alias in ('true', 'false'):
            fail('bad_alias', 'Invalid alias %r' % alias)
        elif not m or not isinstance(b.get('symbolRef'), str) or not b['symbolRef']:
            fail('bad_binding', 'Binding %s needs symbolRef and typeRef Bool|UInt|Bits<n>' % alias)
        elif m[2] and (len(m[2]) > 4 or int(m[2]) > MAX_BITS):
            fail('limit', 'Binding %s exceeds the Bits width budget' % alias)
        elif b.get('phase') not in PHASES:
            fail('bad_phase', 'Binding %s phase must be one of %s' % (alias, ', '.join(PHASES)))
        elif type(b.get('cycleOffset')) is not int or b['cycleOffset'] != 0:
            fail('unsupported_cycle_offset', 'Binding %s: only cycleOffset 0 is supported' % alias)
        else:
            types[alias] = m[1] if m[1] in ('Bool', 'UInt') else 'Bits<%s,%s>' % (m[2], m[3] or 'unsigned')
    for field in ('condition', 'assertion'):
        try:
            if field not in program:
                raise Diagnostic('missing_field', field + ' is required')
            if _type(parse_expression(program[field]), types) != 'Bool':
                raise Diagnostic('type_mismatch', field + ' must be Bool')
        except Diagnostic as d:
            diags.append(dict(d.as_dict(), field=field))
    return dict(status='rejected' if diags else 'accepted', diagnostics=diags)


def resolve_rule(program, symbols):
    """Resolve a checked wrapper against an explicit scoped observation catalog.

    Catalog entries declare typeRef, domainRef, profileId, componentRef and
    phases. No source or RTL values are inferred from symbol names.
    """
    result = check_rule(program)
    if result['status'] != 'accepted':
        return result
    diagnostics = []
    symbols = symbols if isinstance(symbols, dict) else {}

    def canonical_type(value):
        m = TYPE.fullmatch(value) if isinstance(value, str) else None
        return ('Bits<%s,%s>' % (m[2], m[3] or 'unsigned')) if m and m[2] else value

    def fail(code, alias, message):
        diagnostics.append(dict(code=code, alias=alias, message=message, startByte=0, endByte=0))

    for alias, binding in program['bindings'].items():
        symbol = symbols.get(binding['symbolRef'])
        if not isinstance(symbol, dict):
            fail('unresolved_symbol', alias, 'Symbol is absent from the supplied catalog')
            continue
        if any(symbol.get(k) != program[k] for k in ('profileId', 'componentRef', 'domainRef')):
            fail('symbol_scope_mismatch', alias, 'Symbol scope or clock domain differs')
        declared = binding['typeRef']
        actual = symbol.get('typeRef')
        if canonical_type(declared) != canonical_type(actual):
            fail('symbol_type_mismatch', alias, 'Symbol type differs from the binding')
        if not isinstance(symbol.get('phases'), (list, tuple)) or binding['phase'] not in symbol['phases']:
            fail('symbol_phase_unavailable', alias, 'Requested observation phase is unavailable')
    return dict(status='rejected' if diagnostics else 'resolved', diagnostics=diagnostics)
