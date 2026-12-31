"""Evaluate a validated typed AST against one explicit snapshot and clock context.

Function versions and named types must be supplied by the caller. This bridge
uses the specification evaluator and does not implement SystemVerilog semantics.
"""
from . import expression_engine as engine
from . import expression_model as model
from . import expr_eval


def _decode(literal, domain):
    kind = literal['type']
    if kind in ('Int', 'UInt'):
        return dict(type=kind, value=int(literal['value']))
    if kind == 'Bits':
        return dict(type=kind, width=literal['width'], signed=literal['signed'], bits=literal['digits'])
    if kind == 'Enum':
        return dict(type=kind, enum=literal['enumRef'], value=literal['value'])
    if kind == 'Quantity':
        value = dict(type=kind, value=int(literal['value']), unit=literal['unit'])
        if literal['unit'] == 'cycle':
            value['domain'] = domain
        return value
    return dict(type=kind, value=literal['value'])


def _encode(value):
    kind = value['type']
    if kind == 'Bits':
        return dict(type=kind, width=value['width'], signed=value['signed'],
                    digits=value['bits'], logicStates=bool(set(value['bits']) & set('xz')))
    if kind == 'Enum':
        return dict(type=kind, enumRef=value['enum'], value=value['value'])
    if kind == 'Quantity':
        return dict(type=kind, value=str(value['value']), unit=value['unit'])
    return dict(type=kind, value=str(value['value']) if kind in ('Int', 'UInt') else value['value'])


def evaluate(root, context, *, snapshot_id, profile_id, function_versions=None, types=None, cancelled=None):
    """Return an EvalResult for a typed expression, or an explicit non-value status.

    types maps named typeRefs to evaluator type tuples. Missing bindings are
    unobserved. Bindings at another phase, offset or domain never substitute.
    """
    def failure(status, *codes, dependencies=()):
        return dict(status=status, diagnosticRefs=list(codes), dependencyRefs=list(dependencies),
                    inputDigest=context.get('inputDigest') if isinstance(context, dict) else None)

    problems = model.tree_problems(root) + model.context_problems(context)
    if problems:
        return failure('error', *problems)
    if (context['snapshotId'], context['profileId']) != (snapshot_id, profile_id):
        return failure('error', 'CONTEXT_MISMATCH')
    if function_versions is not None and not isinstance(function_versions, dict):
        return failure('error', 'INVALID_FUNCTION_REGISTRY')
    if types is not None and not isinstance(types, dict):
        return failure('error', 'INVALID_TYPE_REGISTRY')
    declarations = {}
    for name, descriptor in (types or {}).items():
        if not isinstance(name, str) or not isinstance(descriptor, (tuple, list)) or not descriptor:
            return failure('error', 'INVALID_TYPE_REGISTRY')
        descriptor = tuple(descriptor)
        valid = (descriptor in (('Bool',), ('Int',), ('UInt',), ('Quantity',))
                 or len(descriptor) == 3 and descriptor[0] == 'Bits' and type(descriptor[1]) is int
                 and 0 < descriptor[1] <= engine.MAX_WIDTH and type(descriptor[2]) is bool
                 or len(descriptor) == 2 and descriptor[0] == 'Enum' and isinstance(descriptor[1], str)
                 and bool(descriptor[1]))
        if not valid:
            return failure('error', 'INVALID_TYPE_REGISTRY')
        declarations[name] = descriptor
    versions = model.function_version_problems(root, function_versions or {})
    if versions:
        return failure('unsupported', *versions)
    bindings, scope, symbols, missing = {}, {}, {}, []
    supplied = {(b['symbolRef'], b['at']['phase'], b['at']['cycleOffset']): b['value']
                for b in context['bindings']}

    def compile_node(node):
        kind = node['kind']
        children = [compile_node(child) for child in node['children']]
        if kind == 'literal':
            name = 'literal_' + str(len(bindings))
            bindings[name] = _decode(node['literal'], context['domainRef'])
            scope[name] = engine._type_of(bindings[name])
            tree = dict(kind='ref', text=name)
        elif kind == 'ref':
            ref = node['ref']
            key = (ref['symbolRef'], ref['domainRef'], ref['phase'], ref['cycleOffset'])
            if key not in symbols:
                name = 'symbol_' + str(len(symbols))
                symbols[key] = name
                scope[name] = None
                if ref['domainRef'] != context['domainRef']:
                    missing.append('DOMAIN_MISMATCH:' + ref['symbolRef'])
                elif (key[0], key[2], key[3]) not in supplied:
                    missing.append('UNBOUND:' + ref['symbolRef'] + '@' + key[2] + '+' + str(key[3]))
                else:
                    bindings[name] = _decode(supplied[(key[0], key[2], key[3])], context['domainRef'])
            tree = dict(kind='ref', text=symbols[key])
        elif kind == 'unary':
            op = {'!': 'not', '-': 'neg'}.get(node['operator'])
            if op is None:
                raise expr_eval._Stop('unsupported', 'LATER_EXTENSION:bitwise', 'bitwise is a later extension')
            tree = dict(kind=op, operand=children[0])
        elif kind == 'binary':
            tree = dict(kind=engine.OPS[node['operator']][1], left=children[0], right=children[1])
        else:
            if node['function'] not in engine._FUNCTIONS:
                raise expr_eval._Stop('unsupported', 'FUNCTION_NOT_ALLOWED', 'function is not supported')
            tree = dict(kind='call', name=node['function'], args=children)
        declared = node.get('typeRef')
        if declared is not None:
            if not isinstance(declared, str) or declared not in declarations:
                raise expr_eval._Stop('unsupported', 'TYPE_REF_UNRESOLVED', 'declared type needs a type registry')
            expected = declarations[declared]
            actual = engine._static_type(tree, bindings, scope)
            if actual is not None and actual != expected:
                raise expr_eval._Stop('error', 'TYPE_REF_MISMATCH', 'declared and inferred types differ')
            if kind == 'ref' and actual is None:
                scope[tree['text']] = expected
        return tree

    try:
        tree = compile_node(root)
    except expr_eval._Stop as stop:
        return failure(stop.status, stop.code, dependencies=sorted({key[0] for key in symbols}))
    except (ValueError, OverflowError):
        return failure('limit', 'INTEGER_CONVERSION_LIMIT')
    result = engine.analyze(tree, bindings, scope, cancelled=cancelled)
    dependencies = sorted({key[0] for key in symbols})
    symbol_diagnostics = {name: 'UNBOUND:' + key[0] + '@' + key[2] + '+' + str(key[3])
                          for key, name in symbols.items()}
    diagnostics = [symbol_diagnostics.get(d.get('ref'), d['code'])
                   for d in result.get('diagnostics', []) if 'code' in d]
    if result['status'] == 'cancelled':
        return failure('error', 'CANCELLED', dependencies=dependencies)
    if result['status'] == 'unknown':
        diagnostics = list(dict.fromkeys(missing + diagnostics)) or ['UNKNOWN']
    else:
        diagnostics = list(dict.fromkeys(diagnostics))
    out = dict(status=result['status'], diagnosticRefs=diagnostics, dependencyRefs=dependencies,
               inputDigest=context['inputDigest'])
    if result['status'] == 'value':
        out['value'] = _encode(result['value'])
        out['typeRef'] = root.get('typeRef') or result['value']['type']
    return out
