"""Candidate data contract for the sael-expr-v1 AST and evaluation context (docs/90 §8.2).

Types and validation only: no parsing, type inference or evaluation. The type of an
expression (ExprNode.typeRef) and its evaluated value (EvalResult.value) are kept apart.
Anything not defined by the specification is rejected, never guessed.
"""
import re

KINDS = ('literal', 'ref', 'unary', 'binary', 'call')
LITERAL_TYPES = ('Bool', 'Int', 'UInt', 'Bits', 'Enum', 'Quantity')
UNARY_OPS = ('!', '-', '~')
BINARY_OPS = ('||', '&&', '==', '!=', '===', '!==', '<', '<=', '>', '>=',
              '+', '-', '*', '/', '%')
FUNCTIONS = ('min', 'max', 'ceil_div', 'clog2', 'wrap_inc', 'is_known', 'prev')
PHASES = ('pre_sample', 'sampled', 'post_update')
STATUSES = ('value', 'unknown', 'unsupported', 'error', 'limit')
LOGIC_STATES = ('0', '1', 'x', 'z')
NODE_FIELDS = ('id', 'kind', 'sourceSpan', 'children', 'typeRef', 'resolution', 'provenance')
CONTEXT_FIELDS = ('snapshotId', 'profileId', 'scopeRef', 'event', 'domainRef', 'phase',
                  'cycleOffset', 'bindings', 'inputDigest', 'limits')
RESULT_FIELDS = ('status', 'value', 'typeRef', 'diagnosticRefs', 'dependencyRefs', 'inputDigest')
_ARITY = {'literal': 0, 'ref': 0, 'unary': 1, 'binary': 2}
_INT = re.compile(r'0|-?[1-9][0-9]*')
_UINT = re.compile(r'0|[1-9][0-9]*')


def _nonneg(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _text(value):
    return isinstance(value, str) and value != ''


def literal_problems(literal):
    if not isinstance(literal, dict):
        return ['literal must be an object']
    kind = literal.get('type')
    if kind not in LITERAL_TYPES:
        return [f'literal type {kind!r} is not one of {LITERAL_TYPES}']
    value = literal.get('value')
    if kind == 'Bool':
        return [] if isinstance(value, bool) else ['Bool value must be true/false']
    if kind == 'Int':
        return [] if isinstance(value, str) and _INT.fullmatch(value) else ['Int value must be a decimal string']
    if kind == 'UInt':
        return [] if isinstance(value, str) and _UINT.fullmatch(value) else ['UInt value must be a non-negative decimal string']
    if kind == 'Enum':
        return [] if _text(literal.get('enumRef')) and _text(value) else ['Enum needs enumRef and value']
    if kind == 'Quantity':
        problems = [] if isinstance(value, str) and _INT.fullmatch(value) else ['Quantity value must be a decimal string']
        return problems + ([] if _text(literal.get('unit')) else ['Quantity needs a unit'])
    width, digits = literal.get('width'), literal.get('digits')
    problems = []
    if not _nonneg(width) or width < 1:
        problems.append('Bits width must be a positive integer')
    if not isinstance(literal.get('signed'), bool):
        problems.append('Bits signed must be boolean')
    if not isinstance(digits, str) or any(c not in LOGIC_STATES for c in digits):
        problems.append('Bits digits must use only 0/1/x/z (MSB first)')
    elif _nonneg(width) and len(digits) != width:
        problems.append('Bits digits length must equal width')
    states = literal.get('logicStates')
    if not isinstance(states, bool):
        problems.append('Bits logicStates must be boolean (true when x/z may occur)')
    elif isinstance(digits, str) and not states and any(c in 'xz' for c in digits):
        problems.append('Bits digits contain x/z but logicStates is false')
    return problems


def _ref_problems(ref):
    if not isinstance(ref, dict):
        return ['ref must be an object']
    problems = [f'ref.{name} is required' for name in ('symbolRef', 'domainRef') if not _text(ref.get(name))]
    if ref.get('phase') not in PHASES:
        problems.append(f'ref.phase must be one of {PHASES}')
    if not _nonneg(ref.get('cycleOffset')):
        problems.append('ref.cycleOffset must be a non-negative integer')
    return problems


def _span_problems(span):
    if (isinstance(span, dict) and _text(span.get('artifactId')) and _nonneg(span.get('startByte'))
            and _nonneg(span.get('endByte')) and span['endByte'] >= span['startByte']):
        return []
    return ['sourceSpan needs artifactId and 0 <= startByte <= endByte']


def _node_local_problems(node, path):
    if not isinstance(node, dict):
        return [f'{path}: node must be an object']
    problems = [f'{path}: unknown field {name}' for name in node if name not in NODE_FIELDS + (
        'literal', 'ref', 'operator', 'function', 'functionSpecVersion')]
    problems += [f'{path}: {name} is required' for name in NODE_FIELDS if name not in node]
    kind, children = node.get('kind'), node.get('children')
    if kind not in KINDS:
        return problems + [f'{path}: kind {kind!r} is not one of {KINDS}']
    payload = {'literal': ('literal',), 'ref': ('ref',), 'unary': ('operator',),
               'binary': ('operator',), 'call': ('function', 'functionSpecVersion')}
    for name in ('literal', 'ref', 'operator', 'function', 'functionSpecVersion'):
        if name in node and name not in payload[kind]:
            problems.append(f'{path}: {name} is not valid for {kind}')
    if not _text(node.get('id')):
        problems.append(f'{path}: id must be text')
    problems += [f'{path}: {p}' for p in _span_problems(node.get('sourceSpan'))]
    if not isinstance(children, list):
        return problems + [f'{path}: children must be a list']
    if kind in _ARITY and len(children) != _ARITY[kind]:
        problems.append(f'{path}: {kind} needs {_ARITY[kind]} children')
    if kind == 'literal':
        problems += [f'{path}: {p}' for p in literal_problems(node.get('literal'))]
    elif kind == 'ref':
        problems += [f'{path}: {p}' for p in _ref_problems(node.get('ref'))]
    elif kind in ('unary', 'binary'):
        allowed = UNARY_OPS if kind == 'unary' else BINARY_OPS
        if node.get('operator') not in allowed:
            problems.append(f'{path}: operator {node.get("operator")!r} is not in the {kind} allow-list')
    else:
        if node.get('function') not in FUNCTIONS:
            problems.append(f'{path}: function {node.get("function")!r} is not in the allow-list')
        if not _text(node.get('functionSpecVersion')):
            problems.append(f'{path}: call needs functionSpecVersion')
    for name in ('typeRef', 'resolution', 'provenance'):
        if node.get(name) is not None and not isinstance(node[name], (str, dict)):
            problems.append(f'{path}: {name} must be null, text or object')
    return problems


# Validation limits protect callers from untrusted, excessively deep or wide ASTs.
# Count occurrences, including shared subtrees, so a DAG cannot expand without bound.
MAX_TREE_DEPTH = 128
MAX_TREE_NODES = 10000


def _walk_nodes(root, path='$'):
    """Visit nodes in source order with bounded memory and detect ancestor cycles."""
    stack = [(iter([(root, path)]), None)]
    active = set()
    count = 0
    while stack:
        iterator, owner = stack[-1]
        try:
            node, current = next(iterator)
        except StopIteration:
            stack.pop()
            if owner is not None:
                active.remove(owner)
            continue
        if count >= MAX_TREE_NODES:
            raise ValueError(f'{current}: tree node limit exceeded')
        if len(stack) > MAX_TREE_DEPTH:
            raise ValueError(f'{current}: tree depth limit exceeded')
        count += 1
        if isinstance(node, dict) and id(node) in active:
            raise ValueError(f'{current}: cyclic tree')
        yield node, current
        children = node.get('children') if isinstance(node, dict) else None
        if isinstance(children, list) and children:
            owner = id(node)
            active.add(owner)
            stack.append((iter(_child_paths(children, current)), owner))


def _child_paths(children, path):
    for index, child in enumerate(children):
        yield child, f'{path}.children[{index}]'


def _tree_problems(root, path, check_ids):
    problems = []
    seen = set()
    try:
        for node, current in _walk_nodes(root, path):
            problems += _node_local_problems(node, current)
            node_id = node.get('id') if isinstance(node, dict) else None
            if check_ids and _text(node_id):
                if node_id in seen:
                    problems.append(f'duplicate node id {node_id!r}')
                seen.add(node_id)
    except ValueError as error:
        problems.append(str(error))
    return problems


def node_problems(node, path='$'):
    return _tree_problems(node, path, False)


def tree_problems(root):
    return _tree_problems(root, '$', True)


def context_problems(context):
    if not isinstance(context, dict):
        return ['EvalContext must be an object']
    problems = [f'unknown field {name}' for name in context if name not in CONTEXT_FIELDS]
    for name in ('snapshotId', 'profileId', 'scopeRef', 'domainRef', 'inputDigest'):
        if not _text(context.get(name)):
            problems.append(f'{name} is required')
    if context.get('event') is None or not _text(context.get('event')):
        problems.append('event is required')
    if context.get('phase') not in PHASES:
        problems.append(f'phase must be one of {PHASES}')
    if not _nonneg(context.get('cycleOffset')):
        problems.append('cycleOffset must be a non-negative integer')
    if not isinstance(context.get('limits'), dict):
        problems.append('limits must be an object')
    bindings = context.get('bindings')
    if not isinstance(bindings, list):
        return problems + ['bindings must be a list']
    keys = set()
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict) or not _text(binding.get('symbolRef')) \
                or not isinstance(binding.get('at'), dict) or 'value' not in binding:
            problems.append(f'bindings[{index}] needs symbolRef, at and value')
            continue
        at = binding['at']
        if at.get('phase') not in PHASES or not _nonneg(at.get('cycleOffset')):
            problems.append(f'bindings[{index}].at needs phase and non-negative cycleOffset')
            continue
        problems += [f'bindings[{index}].value: {p}' for p in literal_problems(binding['value'])]
        key = (binding['symbolRef'], at['phase'], at['cycleOffset'])
        if key in keys:
            problems.append(f'bindings[{index}] duplicates {key}')
        keys.add(key)
    return problems


def context_identity(context):
    """(snapshotId, profileId): two contexts differing in either are different evaluation identities."""
    return (context.get('snapshotId'), context.get('profileId'))


def context_mismatch_problems(expected, actual):
    """Reject mixing results/bindings of another snapshot or profile; never merge them."""
    problems = context_problems(expected) + context_problems(actual)
    if problems:
        return problems
    return [f'{name} differs: {expected[name]!r} != {actual[name]!r}'
            for name in ('snapshotId', 'profileId') if expected[name] != actual[name]]


def _calls(root):
    for node, _ in _walk_nodes(root):
        if isinstance(node, dict) and node.get('kind') == 'call':
            yield node


def function_version_problems(root, supported):
    """supported: {function name: functionSpecVersion} supplied by the caller. The spec does not
    define which versions exist, so a call whose version differs or is not listed is rejected."""
    problems = []
    for call in _calls(root):
        name, version = call.get('function'), call.get('functionSpecVersion')
        if name not in supported:
            problems.append(f'{call.get("id")}: no supported version known for {name!r}')
        elif supported[name] != version:
            problems.append(f'{call.get("id")}: {name} spec version {version!r} != {supported[name]!r}')
    return problems


def unbound_refs(root, context):
    """(symbolRef, phase, cycleOffset, code) of ref nodes lacking evidence in the context.
    Bindings carry no domain, so a ref whose domainRef differs from the context's is not evidenced."""
    bound = {(b['symbolRef'], b['at']['phase'], b['at']['cycleOffset']) for b in context.get('bindings', [])}
    missing = []
    seen = set()
    for node, _ in _walk_nodes(root):
        if not isinstance(node, dict):
            continue
        ref = node.get('ref')
        if node.get('kind') == 'ref' and isinstance(ref, dict):
            key = (ref.get('symbolRef'), ref.get('phase'), ref.get('cycleOffset'))
            if ref.get('domainRef') != context.get('domainRef'):
                entry = key + ('DOMAIN_MISMATCH',)
            elif key not in bound:
                entry = key + ('UNBOUND',)
            else:
                entry = None
            if entry is not None and entry not in seen:
                seen.add(entry)
                missing.append(entry)
    return missing


def unknown_result(context, diagnostic_refs, dependency_refs=()):
    return dict(status='unknown', diagnosticRefs=list(diagnostic_refs),
                dependencyRefs=list(dependency_refs), inputDigest=context['inputDigest'])


def result_if_evidence_missing(root, context):
    """An EvalResult with status unknown when the context lacks evidence for any ref, else None
    (meaning: not decided here). No value is produced from missing evidence."""
    if tree_problems(root) or context_problems(context):
        return None
    missing = unbound_refs(root, context)
    if not missing:
        return None
    return unknown_result(context, [f'{code}:{s}@{p}+{c}' for s, p, c, code in missing], [s for s, _, _, _ in missing])


def result_problems(result):
    if not isinstance(result, dict):
        return ['EvalResult must be an object']
    problems = [f'unknown field {name}' for name in result if name not in RESULT_FIELDS]
    status = result.get('status')
    if status not in STATUSES:
        return problems + [f'status must be one of {STATUSES}']
    if (status == 'value') != ('value' in result):
        problems.append('value is present exactly when status is "value"')
    if status == 'value' and 'value' in result:
        problems += literal_problems(result['value'])
    for name in ('diagnosticRefs', 'dependencyRefs'):
        if not isinstance(result.get(name), list):
            problems.append(f'{name} must be a list')
    if status != 'value' and not result.get('diagnosticRefs'):
        problems.append('a non-value status needs at least one diagnosticRef')
    if not _text(result.get('inputDigest')):
        problems.append('inputDigest is required')
    return problems


def _contract_literal(value):
    kind = value['type']
    if kind == 'Bool':
        return dict(type='Bool', value=value['value'])
    if kind in ('Int', 'UInt'):
        return dict(type=kind, value=str(value['value']))
    if kind == 'Enum':
        return dict(type=kind, value=value['value'], enumRef=value['enumRef'])
    if kind == 'Quantity':
        return dict(type=kind, value=str(value['value']), unit=value['unit'])
    if kind == 'Bits':
        return dict(type=kind, width=value['width'], signed=value['signed'], digits=value['bits'],
                    logicStates=any(c in 'xz' for c in value['bits']))
    raise ValueError('Unsupported result literal type: ' + str(kind))


def eval_result(raw):
    """Map an evaluator outcome (docs/90 §2 EvalResult). 'cancelled' has no EvalResult status and is refused."""
    status = raw['status']
    if status == 'cancelled':
        raise ValueError('cancelled is not an EvalResult status')
    diagnostics = raw.get('diagnostics', [])
    # A captured four-state value is distinct from an unobserved result.
    # Operators that cannot determine a result already return unknown.
    result = dict(status=status,
                  diagnosticRefs=[d['code'] + (f":{d['ref']}" if 'ref' in d else '') for d in diagnostics],
                  dependencyRefs=[d['ref'] for d in diagnostics if d['code'] == 'UNOBSERVED'],
                  inputDigest=raw['inputDigest'])
    if status == 'value':
        result['value'] = _contract_literal(raw['value'])
        result['typeRef'] = raw['value']['type']
    return result
