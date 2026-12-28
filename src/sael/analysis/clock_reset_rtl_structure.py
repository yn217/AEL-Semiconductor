"""Extract candidate stage chains from a bounded, unpreprocessed SV module.

Only direct nonblocking copies in one always_ff are recognized. This is
syntax evidence, not CDC safety, elaboration, width or reset-release proof.
"""
import hashlib
import re

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*\Z")
_TIMESCALE = re.compile(r"(?m)^[ \t]*`timescale[ \t]+[^\r\n]*")
_ZERO = re.compile(r"(?:0|'0|[0-9]+'[bhd]0+)\Z", re.I)
_EVENT = re.compile(r"@\s*\(\s*posedge\s+(\w+)(?:\s+or\s+(posedge|negedge)\s+(\w+))?\s*\)\Z")


def synchronizer_stages(text, *, module, source_signal, destination_signal, clock_signal):
    """Return a source-bound candidate for a direct register chain or unknown.

    Signal names and the destination clock are explicit inputs. Returned spans
    are UTF-8 byte offsets into the supplied original text, with exclusive ends.
    """
    def unknown(reason):
        return dict(status="unknown", reason=reason, safety="not_proven")

    if (not isinstance(text, str) or len(text) > 1024 * 1024
            or len(text.encode('utf8')) > 1024 * 1024):
        return unknown("source exceeds the 1 MiB analysis limit")
    if not all(isinstance(n, str) and _NAME.fullmatch(n)
               for n in (module, source_signal, destination_signal, clock_signal)):
        return unknown("simple module and signal identifiers required")
    # Do not allow the parser to access includes or expand macros. Preserve
    # offsets when removing the one harmless directive supported here.
    clean = _TIMESCALE.sub(lambda m: ' ' * len(m[0].encode('utf8')), text)
    if '`' in clean:
        return unknown("preprocessing is unsupported")
    try:
        from pyslang import syntax
    except ImportError:
        return unknown("pyslang is unavailable")
    tree = syntax.SyntaxTree.fromText(clean)
    if len(tree.diagnostics):
        return unknown("source has syntax diagnostics")
    modules = []
    def find_module(node):
        if isinstance(node, syntax.SyntaxNode) and node.kind.name == 'ModuleDeclaration':
            if node.header.name.valueText == module:
                modules.append(node)
    tree.root.visit(find_module)
    if len(modules) != 1:
        return unknown("module missing or ambiguous")
    unit = modules[0]

    def statements(node):
        if node.kind.name == 'SequentialBlockStatement':
            return list(node.items)
        return [node]

    def assignment(stmt):
        if stmt.kind.name != 'ExpressionStatement' or stmt.expr.kind.name != 'NonblockingAssignmentExpression':
            return None
        expr = stmt.expr
        if expr.left.kind.name != 'IdentifierName':
            return None
        return expr.left.identifier.valueText, expr.right, expr

    writes = {}
    def collect_write(node):
        if not isinstance(node, syntax.SyntaxNode) or not node.kind.name.endswith('AssignmentExpression'):
            return
        if hasattr(node, 'left'):
            token = node.left.getFirstToken()
            if token.kind.name == 'Identifier':
                writes.setdefault(token.valueText, []).append(node.sourceRange.start.offset)
    unit.visit(collect_write)
    candidates = []
    for process in unit.members:
        if process.kind.name != 'AlwaysFFBlock' or process.statement.kind.name != 'TimingControlStatement':
            continue
        timing = process.statement
        event = _EVENT.fullmatch(str(timing.timingControl).strip())
        if not event or event[1] != clock_signal:
            continue
        body = statements(timing.statement)
        reset = []
        if len(body) == 1 and body[0].kind.name == 'ConditionalStatement':
            cond = body[0]
            if not event[2] or not cond.elseClause:
                continue
            predicate = str(cond.predicate).strip()
            expected = ('!' if event[2] == 'negedge' else '') + event[3]
            if predicate != expected:
                continue
            reset = [assignment(s) for s in statements(cond.statement)]
            if any(a is None or not _ZERO.fullmatch(str(a[1]).strip()) for a in reset):
                continue
            body = statements(cond.elseClause.clause)
        elif event[2]:
            continue
        assignments = [assignment(s) for s in body]
        if any(a is None or a[1].kind.name != 'IdentifierName' for a in assignments):
            continue
        by_name = {}
        for name, rhs, expr in assignments:
            by_name.setdefault(name, []).append((rhs.identifier.valueText, expr))
        chain, seen, current = [], set(), destination_signal
        while current != source_signal and current not in seen and len(chain) < 64:
            seen.add(current)
            choices = by_name.get(current, [])
            if len(choices) != 1:
                break
            prior, expr = choices[0]
            allowed = [expr.sourceRange.start.offset] + [a[2].sourceRange.start.offset for a in reset if a[0] == current]
            if sorted(writes.get(current, [])) != sorted(allowed):
                break  # Other drivers, slices and repeated assignments are ambiguous.
            chain.append(expr)
            current = prior
        if chain and current == source_signal:
            candidates.append(list(reversed(chain)))
    if len(candidates) != 1:
        return unknown("direct synchronizer chain missing or ambiguous")
    chain = candidates[0]
    spans = [dict(startByte=n.sourceRange.start.offset, endByte=n.sourceRange.end.offset) for n in chain]
    return dict(status="candidate", rtlStages=len(chain), spans=spans,
                stageSignals=[n.left.identifier.valueText for n in chain],
                sourceHash=hashlib.sha256(text.encode('utf8')).hexdigest(), module=module,
                clockSignal=clock_signal, sourceSignal=source_signal, destinationSignal=destination_signal,
                safety="not_proven")
