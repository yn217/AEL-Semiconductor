"""Conservative parser for structured requirement conditions.

Offsets are UTF-8 bytes relative to the supplied field. No RTL-derived values,
type inference, four-state evaluation or natural-language interpretation.
"""
import re

TOKEN = re.compile(r"\s+|[0-9]+'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+"
                   r"|[0-9]+|[A-Za-z_][A-Za-z0-9_]*|&&|\|\||===|!==|==|!=|<=|>=|[!<>()~&^|+\-*/%,]")
OPS = {'*': (10, 'mul'), '/': (10, 'div'), '%': (10, 'mod'), '+': (9, 'add'), '-': (9, 'sub'),
'||': (1, 'or'), '&&': (2, 'and'), '|': (3, 'bit_or'), '^': (4, 'bit_xor'),
       '&': (5, 'bit_and'), '==': (6, 'eq'), '!=': (6, 'ne'),
       '===': (6, 'case_eq'), '!==': (6, 'case_ne'),
       '<': (7, 'lt'), '<=': (7, 'le'), '>': (7, 'gt'), '>=': (7, 'ge')}


UNSUPPORTED_MULTI = ('<<<', '>>>', '<<', '>>', '**', '~&', '~|', '~^', '^~')
UNSUPPORTED_SINGLE = '+-*/%=?:{}[].,;@'


class LiteralError(ValueError):
    pass


class _Budget(Exception):
    pass


class _Unsupported(Exception):
    pass


ARITHMETIC = ('+', '-', '*', '/', '%')
_UNARY = {'!': 'not', '~': 'bit_not', '-': 'neg'}


def parse_condition(text, max_chars=4096, max_tokens=256, max_depth=32, arithmetic=True):
    """Budgets default to the conservative parser values; None disables a budget. A budget
    overrun is returned as kind=unknown, code=limit_exceeded, budget=<name> so callers can report a limit.
    Arithmetic outside function arguments is unsupported when arithmetic=False (rule programs)."""
    if not isinstance(text, str):
        raise ValueError('Condition must be text')

    def unknown(reason, code='syntax_error', span=None, budget=None):
        result = dict(kind='unknown', text=text, reason=reason, code=code,
                      startByte=0, endByte=len(text.encode('utf8')))
        if span:
            result['diagnosticSpan'] = dict(startByte=span[0], endByte=span[1])
        if budget:
            result['budget'] = budget
        return result

    if max_chars is not None and len(text) > max_chars:
        return unknown('Condition exceeds parser budget', 'limit_exceeded', budget='chars')
    tokens, pos, byte_pos = [], 0, 0
    while pos < len(text):
        unsupported = next((op for op in UNSUPPORTED_MULTI if text.startswith(op, pos)), None)
        match = None if unsupported else TOKEN.match(text, pos)
        if unsupported is None and not match and text[pos] in UNSUPPORTED_SINGLE:
            unsupported = text[pos]
        if unsupported:
            start = byte_pos
            return unknown('Unsupported operator: ' + unsupported, 'unsupported_operator',
                           (start, start + len(unsupported.encode())))
        if not match:
            start = byte_pos
            return unknown('Unknown token: ' + text[pos], 'unknown_token',
                           (start, start + len(text[pos].encode())))
        raw = match.group()
        end_byte = byte_pos + len(raw.encode('utf8'))
        if not raw.isspace():
            tokens.append((raw, byte_pos, end_byte))
            if max_tokens is not None and len(tokens) > max_tokens:
                return unknown('Condition exceeds token budget', 'limit_exceeded', budget='tokens')
        pos, byte_pos = match.end(), end_byte
    cursor = 0
    call_depth = 0

    def expression(minimum=1, depth=0):
        nonlocal cursor, call_depth
        if max_depth is not None and depth > max_depth:
            raise _Budget
        if cursor >= len(tokens):
            raise ValueError
        raw, start, end = tokens[cursor]
        cursor += 1
        if raw == '-' and cursor < len(tokens) and tokens[cursor][0].isdigit() and "'" not in tokens[cursor][0] \
                and tokens[cursor][1] == end:
            left = dict(kind='literal', text='-' + tokens[cursor][0], startByte=start,
                        endByte=tokens[cursor][2], type='unknown')
            cursor += 1
        elif raw in ('!', '~', '-'):
            child = expression(11, depth+1)
            left = dict(kind=_UNARY[raw], operand=child, startByte=start, endByte=child['endByte'])
        elif raw == '(':
            child = expression(1, depth+1)
            if cursor >= len(tokens) or tokens[cursor][0] != ')':
                raise ValueError
            end = tokens[cursor][2]
            cursor += 1
            left = dict(kind='group', operand=child, startByte=start, endByte=end)
        elif raw[0].isalpha() or raw[0] == '_':
            if cursor < len(tokens) and tokens[cursor][0] == '(':
                cursor += 1
                args = []
                if cursor < len(tokens) and tokens[cursor][0] == ')':
                    end = tokens[cursor][2]
                    cursor += 1
                else:
                    while True:
                        call_depth += 1
                        try:
                            args.append(expression(1, depth+1))
                        finally:
                            call_depth -= 1
                        if cursor >= len(tokens) or tokens[cursor][0] not in (',', ')'):
                            raise ValueError
                        closing = tokens[cursor][0] == ')'
                        end = tokens[cursor][2]
                        cursor += 1
                        if closing:
                            break
                left = dict(kind='call', name=raw, args=args, startByte=start, endByte=end)
            else:
                left = dict(kind='ref', text=raw, startByte=start, endByte=end, type='unknown')
        elif raw[0].isdigit():
            if "'" in raw:
                width, literal = raw.split("'", 1)
                if literal[0].lower() == 's':
                    literal = literal[1:]
                base, digits = literal[0].lower(), literal[1:].lower().replace('_', '')
                allowed = {'b': '01xz?', 'o': '01234567xz?', 'd': '0123456789xz?',
                           'h': '0123456789abcdefxz?'}[base]
                if not width.strip('0') or not digits or any(d not in allowed for d in digits):
                    raise LiteralError(start, end)
            left = dict(kind='literal', text=raw, startByte=start, endByte=end, type='unknown')
        else:
            raise ValueError
        while cursor < len(tokens) and tokens[cursor][0] in OPS:
            op = tokens[cursor][0]
            precedence, kind = OPS[op]
            if precedence < minimum:
                break
            if op in ARITHMETIC and not arithmetic and not call_depth:
                raise _Unsupported(op, tokens[cursor][1], tokens[cursor][2])
            if kind in ('lt', 'le', 'gt', 'ge') and left['kind'] in ('lt', 'le', 'gt', 'ge'):
                raise ValueError
            cursor += 1
            right = expression(precedence+1, depth+1)
            left = dict(kind=kind, left=left, right=right, startByte=left['startByte'], endByte=right['endByte'])
        return left

    try:
        tree = expression()
        if cursor != len(tokens):
            raise ValueError
        return tree
    except LiteralError as error:
        return unknown('Invalid literal', 'invalid_literal', (error.args[0], error.args[1]))
    except _Unsupported as error:
        start, end = error.args[1], error.args[2]
        return unknown('Unsupported operator: ' + error.args[0], 'unsupported_operator', (start, end))
    except _Budget:
        return unknown('Condition exceeds depth budget', 'limit_exceeded', budget='depth')
    except ValueError:
        return unknown('Invalid or unsupported expression', 'syntax_error')


def parse_expected(text):
    """Recognize a single observed equality, without interpreting it as an assignment."""
    if not isinstance(text, str):
        raise ValueError('Expected value must be text')
    if len(text) > 4096:
        return dict(kind='unknown', text=text, reason='Expected value exceeds parser budget',
                    startByte=0, endByte=len(text.encode()))
    match = re.fullmatch(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)\s*([0-9]+(?:'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+)?)\s*", text)
    if match:
        literal = parse_condition(match[2])
        if literal['kind'] == 'literal':
            def span(group):
                return dict(startByte=len(text[:match.start(group)].encode()),
                            endByte=len(text[:match.end(group)].encode()))
            return dict(kind='observed_equality',
                        target=dict(kind='ref', text=match[1], **span(1)),
                        value=dict(kind='literal', text=match[2], **span(2)),
                        type='unknown', startByte=0, endByte=len(text.encode()))
    return dict(kind='unknown', text=text, reason='Expected outcome requires review',
                startByte=0, endByte=len(text.encode()))


def parse_timing(text):
    """Preserve explicit phase labels and any unparsed reference."""
    if not isinstance(text, str):
        raise ValueError('Timing must be text')
    if len(text) > 4096:
        return dict(kind='unknown', text=text, reason='Timing exceeds parser budget')
    match = re.fullmatch(r"\s*((?:pre|sample|post)\[[A-Za-z_][A-Za-z0-9_]*\](?:\s*/\s*(?:pre|sample|post)\[[A-Za-z_][A-Za-z0-9_]*\])*)"
                         r"(?:\s+according to\s+(.+?))?\s*", text, re.IGNORECASE)
    if not match:
        return dict(kind='unknown', text=text, reason='Timing requires review')
    phases = []
    for phase in re.finditer(r"(pre|sample|post)\[([A-Za-z_][A-Za-z0-9_]*)\]", match[1], re.IGNORECASE):
        start, end = match.start(1)+phase.start(), match.start(1)+phase.end()
        phases.append(dict(phase=phase[1].lower(), index=phase[2],
                           startByte=len(text[:start].encode()), endByte=len(text[:end].encode())))
    return dict(kind='phase_labels', phases=phases, reference=match[2],
                referenceState='unresolved' if match[2] else 'absent', clock='unknown', latency='unknown')


def describe_acceptance(ac):
    return dict(acceptanceId=ac['id'], field='condition', tree=parse_condition(ac['condition']),
                expected=parse_expected(ac['expected']), timing=parse_timing(ac['timing']),
                exceptions=[dict(kind='unresolved', text=t) for t in ac.get('exceptions', [])],
                reviewState='candidate')


def acceptance_search_limits(description):
    """Report interpretation gaps that identifier search cannot resolve."""
    limits = []
    if description['tree']['kind'] == 'unknown':
        limits.append('condition_unparsed')
    if description['expected']['kind'] == 'unknown':
        limits.append('expected_unparsed')
    timing = description['timing']
    if timing['kind'] == 'unknown' or timing.get('clock') == 'unknown':
        limits.append('timing_unresolved')
    if description['exceptions']:
        limits.append('exceptions_unresolved')
    return limits


def acceptance_references(acceptance, descriptions):
    """Collect explicit identifiers for search, keeping their source roles separate."""
    refs = {}
    def add(name, role, aid):
        entry = refs.setdefault(name, dict(roles=set(), acceptanceIds=set()))
        entry['roles'].add(role)
        entry['acceptanceIds'].add(aid)
    def visit(tree, aid):
        if tree['kind'] == 'ref':
            add(tree['text'], 'condition', aid)
        for key in ('left', 'right', 'operand'):
            if key in tree:
                visit(tree[key], aid)
        for arg in tree.get('args', []):
            visit(arg, aid)
    for ac, description in zip(acceptance, descriptions):
        for signal in ac['observables']:
            add(signal, 'observable', ac['id'])
        visit(description['tree'], ac['id'])
        expected = description['expected']
        if expected['kind'] == 'observed_equality':
            add(expected['target']['text'], 'expected', ac['id'])
    return {name: dict(roles=sorted(entry['roles']), acceptanceIds=sorted(entry['acceptanceIds']))
            for name, entry in refs.items()}
