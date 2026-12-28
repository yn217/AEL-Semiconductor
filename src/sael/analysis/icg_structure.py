"""Extract named ICG connections without assuming cell-library behavior."""
import hashlib

from .clock_reset_rtl_structure import _NAME, _TIMESCALE


def icg_connections(text, *, module, instance, cell_type, ports, output_signal):
    """Return explicit port connections for a caller-specified ICG cell mapping.

    The role-to-port mapping is supplied by the caller. This does not verify
    library semantics, clock gating checks, or glitch freedom.
    """
    def unknown(reason):
        return dict(status='unknown', reason=reason, safety='not_proven')

    roles = ('clock', 'enable', 'testEnable', 'output')
    if (not isinstance(text, str) or len(text) > 1024 * 1024 or len(text.encode('utf8')) > 1024 * 1024
            or not isinstance(ports, dict) or set(ports) != set(roles)):
        return unknown('bounded source and explicit port mapping required')
    names = [module, instance, cell_type, output_signal, *(ports[r] for r in roles)]
    if not all(isinstance(n, str) and _NAME.fullmatch(n) for n in names) or len(set(ports.values())) != len(roles):
        return unknown('simple identifiers and distinct ports required')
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
    instances = []
    for member in modules[0].members:
        if member.kind.name != 'HierarchyInstantiation':
            continue
        for inst in member.instances:
            if (inst.kind.name == 'HierarchicalInstance' and inst.decl is not None
                    and inst.decl.name.valueText == instance):
                instances.append((member, inst))
    if len(instances) != 1 or instances[0][0].type.valueText != cell_type:
        return unknown('named cell instance missing, ambiguous or of another type')
    _, inst = instances[0]
    if len(inst.decl.dimensions):
        return unknown('instance arrays are unsupported')
    direct_writes = []
    def collect_write(node):
        if (isinstance(node, syntax.SyntaxNode) and node.kind.name.endswith('AssignmentExpression')
                and hasattr(node, 'left')):
            token = node.left.getFirstToken()
            if token.kind.name == 'Identifier' and token.valueText == output_signal:
                direct_writes.append(node)
    modules[0].visit(collect_write)
    if direct_writes:
        return unknown('cell output also has a direct assignment')
    connections = {}
    for port in inst.connections:
        if not isinstance(port, syntax.SyntaxNode):
            continue
        if port.kind.name != 'NamedPortConnection' or port.expr is None:
            return unknown('explicit named port connections required')
        name, signal = port.name.valueText, str(port.expr).strip()
        if name in connections or not _NAME.fullmatch(signal):
            return unknown('duplicate port or non-identifier connection')
        connections[name] = (signal, port.sourceRange)
    if any(ports[r] not in connections for r in roles):
        return unknown('required clock, enable, test enable or output port missing')
    signals = {r: connections[ports[r]][0] for r in roles}
    if signals['output'] != output_signal:
        return unknown('cell output does not match requested signal')
    spans = {r: dict(startByte=connections[ports[r]][1].start.offset,
                     endByte=connections[ports[r]][1].end.offset) for r in roles}
    return dict(status='candidate', module=module, instance=instance, cellType=cell_type,
                portRoles=dict(ports), signals=signals, spans=spans,
                sourceHash=hashlib.sha256(text.encode('utf8')).hexdigest(),
                cellSemantics='caller_supplied', safety='not_proven')
