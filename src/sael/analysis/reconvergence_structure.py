"""Find a direct combinational sink of independently synchronized paths."""
import hashlib
import re

from .clock_reset_rtl_structure import _NAME, _TIMESCALE, synchronizer_stages


def reconvergence_structure(text, *, module, clock_signal, paths, sink_signal):
    """Return a bounded candidate, or unknown when the requested paths are incomplete.

    Paths explicitly identify source and synchronized signals. The caller binds
    their source-domain membership. Only a direct combinational assignment to
    the requested sink is checked. Absence of a match cannot establish safety.
    """
    def unknown(reason):
        return dict(status='unknown', reason=reason, safety='not_proven')

    if (not isinstance(text, str) or len(text) > 1024 * 1024 or len(text.encode('utf8')) > 1024 * 1024
            or not isinstance(paths, list) or not 2 <= len(paths) <= 8
            or not all(isinstance(s, str) and _NAME.fullmatch(s) for s in (module, clock_signal, sink_signal))):
        return unknown('bounded source, identifiers and 2–8 paths required')
    ids, destinations, occupied, stages, chains = set(), set(), set(), set(), []
    for path in paths:
        if (not isinstance(path, dict) or not isinstance(path.get('id'), str) or not path['id'].strip()
                or path['id'] in ids or not isinstance(path.get('destinationSignal'), str)
                or path['destinationSignal'] in destinations):
            return unknown('path IDs and destinations must be distinct')
        ids.add(path['id'])
        destinations.add(path['destinationSignal'])
        chain = synchronizer_stages(text, module=module, source_signal=path.get('sourceSignal'),
            destination_signal=path['destinationSignal'], clock_signal=clock_signal)
        if chain['status'] != 'candidate':
            return unknown('a synchronization path is unconfirmed')
        offsets = {span['startByte'] for span in chain['spans']}
        if occupied & offsets:
            return unknown('synchronization paths share a register stage')
        occupied.update(offsets)
        stages.update(chain['stageSignals'])
        chains.append(dict(id=path['id'], sourceSignal=path['sourceSignal'],
                           destinationSignal=path['destinationSignal'], spans=chain['spans']))
    if any(p['sourceSignal'] in stages for p in chains):
        return unknown('a path starts at a synchronized stage')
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
    units = []
    def find(node):
        if isinstance(node, syntax.SyntaxNode) and node.kind.name == 'ModuleDeclaration' and node.header.name.valueText == module:
            units.append(node)
    tree.root.visit(find)
    if len(units) != 1:
        return unknown('module missing or ambiguous')
    writes = []
    def collect(node):
        if (isinstance(node, syntax.SyntaxNode) and node.kind.name.endswith('AssignmentExpression')
                and hasattr(node, 'left')):
            token = node.left.getFirstToken()
            if token.kind.name == 'Identifier' and token.valueText == sink_signal:
                writes.append(node)
    units[0].visit(collect)
    if len(writes) != 1 or writes[0].parent.kind.name != 'ContinuousAssign' or writes[0].left.kind.name != 'IdentifierName':
        return unknown('unique direct continuous sink assignment required')
    rhs = writes[0].right
    # Restrict to simple Boolean/bitwise expressions. Calls, selects, hierarchy,
    # casts and other constructs need a semantic analysis beyond this evidence.
    expression = str(rhs).strip()
    ident = r'[A-Za-z_][A-Za-z0-9_$]*'
    if not re.fullmatch(rf'[!~\s]*{ident}(?:\s*(?:&&|\|\||[&|^])\s*[!~\s]*{ident})+', expression):
        return unknown('sink expression is outside the supported direct operators')
    names = set(re.findall(ident, expression))
    if not destinations <= names or sink_signal in destinations:
        return unknown('requested synchronized outputs do not all reach the sink')
    r = writes[0].sourceRange
    return dict(status='candidate', module=module, clockSignal=clock_signal, sinkSignal=sink_signal,
                paths=chains, sinkSpan=dict(startByte=r.start.offset, endByte=r.end.offset),
                sourceHash=hashlib.sha256(text.encode('utf8')).hexdigest(), safety='not_proven')
