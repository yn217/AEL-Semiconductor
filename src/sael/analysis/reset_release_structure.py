"""Conservative RTL evidence for a simple asynchronous reset-release chain."""
import hashlib
import re

from .clock_reset_rtl_structure import _NAME, _TIMESCALE, _EVENT, _ZERO


def reset_release_structure(text, *, module, clock_signal, reset_signal, stage_signal):
    """Identify a direct zero-reset, shift-in-one release register.

    Only literal packed widths and a single always_ff driver are supported.
    Byte spans refer to the supplied original UTF-8 text. No clock activity or
    release completion is inferred from this structural observation.
    """
    def unknown(reason):
        return dict(status='unknown', reason=reason, safety='not_proven')

    if not isinstance(text, str) or len(text) > 1024 * 1024 or len(text.encode('utf8')) > 1024 * 1024:
        return unknown('source exceeds the 1 MiB analysis limit')
    if not all(isinstance(v, str) and _NAME.fullmatch(v) for v in (module, clock_signal, reset_signal, stage_signal)):
        return unknown('simple identifiers required')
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
    unit = units[0]
    raw = text.encode('utf8')
    widths, writes = [], []
    def collect(node):
        if not isinstance(node, syntax.SyntaxNode):
            return
        if node.kind.name == 'DataDeclaration':
            names = [d.name.valueText for d in node.declarators if isinstance(d, syntax.SyntaxNode)]
            if stage_signal in names:
                r = node.type.sourceRange
                typename = raw[r.start.offset:r.end.offset].decode('utf8').strip()
                match = re.fullmatch(r'(?:logic|reg|bit)\s*\[\s*(\d+)\s*:\s*0\s*\]', typename)
                widths.append(int(match[1]) + 1 if match else None)
        if node.kind.name.endswith('AssignmentExpression') and hasattr(node, 'left'):
            token = node.left.getFirstToken()
            if token.kind.name == 'Identifier' and token.valueText == stage_signal:
                writes.append(node.sourceRange.start.offset)
    unit.visit(collect)
    if len(widths) != 1 or widths[0] is None or not 2 <= widths[0] <= 64:
        return unknown('literal packed stage width missing or unsupported')
    width = widths[0]
    def items(node):
        return list(node.items) if node.kind.name == 'SequentialBlockStatement' else [node]
    def assign(node):
        if (node.kind.name == 'ExpressionStatement' and node.expr.kind.name == 'NonblockingAssignmentExpression'
                and node.expr.left.kind.name == 'IdentifierName' and node.expr.left.identifier.valueText == stage_signal):
            return node.expr
        return None
    candidates = []
    for process in unit.members:
        if process.kind.name != 'AlwaysFFBlock' or process.statement.kind.name != 'TimingControlStatement':
            continue
        timing = process.statement
        event = _EVENT.fullmatch(str(timing.timingControl).strip())
        if not event or event[1] != clock_signal or not event[2] or event[3] != reset_signal:
            continue
        body = items(timing.statement)
        if len(body) != 1 or body[0].kind.name != 'ConditionalStatement':
            continue
        cond = body[0]
        if not cond.elseClause or str(cond.predicate).strip() != ('!' if event[2] == 'negedge' else '') + reset_signal:
            continue
        clear, release = items(cond.statement), items(cond.elseClause.clause)
        if len(clear) != 1 or len(release) != 1:
            continue
        clear, release = assign(clear[0]), assign(release[0])
        if clear is None or release is None or not _ZERO.fullmatch(str(clear.right).strip()):
            continue
        if sorted(writes) != sorted([clear.sourceRange.start.offset, release.sourceRange.start.offset]):
            continue
        select = r'\[\s*0\s*\]' if width == 2 else rf'\[\s*{width-2}\s*:\s*0\s*\]'
        shift = rf"\{{\s*{re.escape(stage_signal)}\s*{select}\s*,\s*1'[bB]1\s*\}}"
        if not re.fullmatch(shift, str(release.right).strip()):
            continue
        candidates.append((clear, release, 'low' if event[2] == 'negedge' else 'high'))
    if len(candidates) != 1:
        return unknown('direct reset release chain missing or ambiguous')
    clear, release, polarity = candidates[0]
    spans = [dict(startByte=n.sourceRange.start.offset, endByte=n.sourceRange.end.offset) for n in (clear, release)]
    return dict(status='candidate', rtlStages=width, polarity=polarity, assertion='async', deassertion='sync',
                clockSignal=clock_signal, resetSignal=reset_signal, stageSignal=stage_signal, module=module,
                sourceHash=hashlib.sha256(raw).hexdigest(), spans=spans, safety='not_proven')
