"""Source-bound evidence for a direct combinational clock mux expression."""
import hashlib

from .clock_reset_rtl_structure import _NAME, _TIMESCALE


def clock_mux_structure(text, *, module, output_signal):
    """Identify a unique direct `assign out = sel ? a : b` in one module.

    A conditional expression does not establish glitch-free switching. The
    returned branch order is [when true, when false] and spans are UTF-8 bytes.
    """
    def unknown(reason):
        return dict(status='unknown', reason=reason, safety='not_proven', glitchFree='unknown')

    if (not isinstance(text, str) or len(text) > 1024 * 1024 or len(text.encode('utf8')) > 1024 * 1024
            or not all(isinstance(s, str) and _NAME.fullmatch(s) for s in (module, output_signal))):
        return unknown('bounded source and simple identifiers required')
    clean = _TIMESCALE.sub(lambda m: ' ' * len(m[0].encode('utf8')), text)
    if '`' in clean:
        return unknown('preprocessing is unsupported')
    try:
        from pyslang import syntax
    except ImportError:
        return unknown('pyslang is unavailable')
    tree = syntax.SyntaxTree.fromText(clean)
    if len(tree.diagnostics):
        return unknown('source has syntax diagnostics')
    modules = []
    def find(node):
        if isinstance(node, syntax.SyntaxNode) and node.kind.name == 'ModuleDeclaration' and node.header.name.valueText == module:
            modules.append(node)
    tree.root.visit(find)
    if len(modules) != 1:
        return unknown('module missing or ambiguous')
    writes = []
    def collect(node):
        if (isinstance(node, syntax.SyntaxNode) and node.kind.name.endswith('AssignmentExpression')
                and hasattr(node, 'left')):
            first = node.left.getFirstToken()
            if first.kind.name == 'Identifier' and first.valueText == output_signal:
                writes.append(node)
    modules[0].visit(collect)
    if len(writes) != 1:
        return unknown('output driver missing or ambiguous')
    expr = writes[0]
    if (expr.kind.name != 'AssignmentExpression' or expr.parent.kind.name != 'ContinuousAssign'
            or expr.left.kind.name != 'IdentifierName' or expr.right.kind.name != 'ConditionalExpression'):
        return unknown('output is not a direct conditional continuous assignment')
    mux = expr.right
    select = str(mux.predicate).strip()
    if not _NAME.fullmatch(select) or mux.left.kind.name != 'IdentifierName' or mux.right.kind.name != 'IdentifierName':
        return unknown('select and inputs must be simple identifiers')
    inputs = [mux.left.identifier.valueText, mux.right.identifier.valueText]
    if inputs[0] == inputs[1] or output_signal in inputs or select == output_signal:
        return unknown('clock branches or select are not distinct from output')
    r = expr.sourceRange
    return dict(status='candidate', module=module, outputSignal=output_signal, select=select, inputSignals=inputs,
                sourceHash=hashlib.sha256(text.encode('utf8')).hexdigest(),
                span=dict(startByte=r.start.offset, endByte=r.end.offset), safety='not_proven', glitchFree='unknown')
