"""Bounded profile elaboration in a disposable pyslang subprocess."""
import argparse
from collections import deque
from functools import lru_cache
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from pathlib import PurePosixPath, PureWindowsPath

MAX_INPUT = 32 * 1024**2
MAX_NODES = 20000
CONNECTION_LIMIT = 100

# Skip comments, strings and escaped identifiers before inspecting directives.
# Keep match offsets rather than slicing the remaining file for each include.
_SV_DIRECTIVE_TOKENS = re.compile(
    r'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|"(?:\\[\s\S]|[^"\\])*(?:"|\Z)|'
    r'\\[^\s]+|`[A-Za-z_][A-Za-z0-9_$]*')
_LITERAL_INCLUDE = re.compile(r'[ \t]+"([^"\r\n]+)"[ \t]*(?://[^\r\n]*)?(?:\r?\n|\Z)')


def literal_includes(text):
    """Yield actual literal include directives without interpreting source text."""
    for token in _SV_DIRECTIVE_TOKENS.finditer(text):
        if token.group() != '`include':
            continue
        match = _LITERAL_INCLUDE.match(text, token.end())
        if match is None:
            raise ValueError("Only literal include paths are supported")
        yield model_loader_path(match[1])


def payload(model, cancel_event=None):
    from source_index import IndexCancelled
    profile = model.profiles[model.profile]
    by_path = {r["path"].replace("\\", "/"): rid for rid, r in model.records.items()
               if r["kind"] == "Artifact" and model.profile in r.get("profiles", [])}
    sources, includes, visited, size, has_includes = [], [], set(), 0, False
    edges = {}
    include_dirs = [model_loader_path(p) for p in profile["includeDirs"]]
    pending = deque((model_loader_path(p), True) for p in profile["orderedSources"])
    scheduled = {path for path, _ in pending}

    @lru_cache(maxsize=4096)
    def resolve_include(parent, name):
        import model_loader
        for base in [parent, *include_dirs]:
            candidate = str(PurePosixPath(base) / name)
            actual = model_loader.safe_path(model.root, candidate)
            if actual.is_file():
                if candidate not in by_path or by_path[candidate] not in model.sources:
                    raise ValueError("Include must be registered in the active profile: " + name)
                return candidate
        raise ValueError("Include must be registered in the active profile: " + name)

    while pending:
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Elaboration canceled")
        path, ordered = pending.popleft()
        if path in visited:
            continue
        visited.add(path)
        aid = by_path.get(path)
        if aid not in model.sources:
            raise ValueError("Ordered source is not registered: " + path)
        source = model.sources[aid]
        with source.path.open("rb") as stream:
            source.check(stream)
            raw = stream.read(min(source.stamp[2] + 1, MAX_INPUT + 1 - size))
            source.check(stream)
        size += len(raw)
        if size > MAX_INPUT:
            raise ValueError("Elaboration input exceeds 32 MiB")
        text = raw.decode("utf-8-sig")
        for name in literal_includes(text):
            has_includes = True
            found = resolve_include(str(PurePosixPath(path).parent), name)
            edges.setdefault(aid, set()).add(by_path[found])
            if found not in scheduled:
                scheduled.add(found)
                pending.append((found, False))
        (sources if ordered else includes).append(dict(id=aid, path=path, text=text))
    return dict(profileId=model.profile, sources=sources, tops=profile["topModules"], defines=profile["defines"],
                parameters=profile["parameterOverrides"], includes=includes, includeDirs=include_dirs,
                languageMode=profile.get("languageMode"), toolMode=profile.get("toolMode"),
                hasIncludes=has_includes, includeEdges={k: sorted(v) for k, v in sorted(edges.items())})


def model_loader_path(value):
    """Only portable project-relative paths can be staged."""
    path = PurePosixPath(value.replace("\\", "/"))
    if (path.is_absolute() or PureWindowsPath(value).anchor or ".." in path.parts
            or ":" in value or "\0" in value):
        raise ValueError("Unsafe compilation path")
    return str(path)


def validate_staged_includes(files, include_dirs):
    """Allow only literal includes resolving to explicitly staged files."""
    registered = {model_loader_path(path) for path in files}
    dirs = [model_loader_path(path) for path in include_dirs]
    for path, text in files.items():
        if isinstance(text, bytes):
            text = text.decode("utf-8-sig")
        parent = PurePosixPath(model_loader_path(path)).parent
        for name in literal_includes(text):
            candidates = [str(PurePosixPath(base) / name) for base in [parent, *dirs]]
            if not any(candidate in registered for candidate in candidates):
                raise ValueError("Include must be registered in the staged profile: " + name)


def _key(path):
    """pyslang may report a path relative to the CWD when the file is on the CWD's drive."""
    return os.path.normcase(os.path.abspath(str(path)))


def normalized_digest(result):
    """Digest of the elaborated design only; platform, diagnostics text and temp paths are excluded so one input compares equal across OSes."""
    import hashlib
    keys = ("status", "items", "unselected", "unresolved", "drivers", "truncated")
    raw = json.dumps({k: result.get(k) for k in keys}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def include_cycles(edges):
    """Cycles in {file: [included files]}; each cycle starts and ends at the same file."""
    cycles, state, stack, positions = [], {}, [], {}
    for node in sorted(edges):
        if node in state:
            continue
        state[node], positions[node] = 1, len(stack)
        stack.append(node)
        frames = [iter(sorted(edges.get(node, ())))]
        while frames:
            nxt = next(frames[-1], None)
            if nxt is None:
                finished = stack.pop()
                positions.pop(finished)
                state[finished] = 2
                frames.pop()
            elif state.get(nxt) == 1:
                cycles.append(stack[positions[nxt]:] + [nxt])
            elif nxt not in state:
                state[nxt], positions[nxt] = 1, len(stack)
                stack.append(nxt)
                frames.append(iter(sorted(edges.get(nxt, ()))))
    return cycles


def compile_profile(data):
    cycles = include_cycles(data.get("includeEdges") or {})
    if cycles:
        result = dict(status="error", diagnostics="Include cycle detected", items=[],
                      truncated=False, includeCycles=cycles)
    else:
        result = _stage_and_compile(data)
    try:
        from importlib.metadata import version
        parser = version("pyslang")
    except Exception:
        parser = None
    import platform
    output_digest = normalized_digest(result)
    if "includeEdges" in data:
        result["includeEdges"] = data["includeEdges"]
    result.update(parserVersion=parser, platform=platform.platform(), normalizedDigest=output_digest,
                  executionEvidence=dict(inputDigest=config_digest(data), outputDigest=output_digest,
                                         parserVersion=parser, status=result.get("status")))
    return result


def _stage_and_compile(data):
    if data.get("includes") or data.get("hasIncludes"):
        validate_staged_includes({s["path"]: s["text"] for s in data["sources"] + data.get("includes", [])},
                                 data.get("includeDirs", []))
        with tempfile.TemporaryDirectory(prefix="sael-elab-") as tmp:
            root = Path(tmp)
            files = {}
            for source in data["sources"] + data["includes"]:
                path = root / model_loader_path(source["path"])
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source["text"], encoding="utf-8", newline="")
                files[_key(path)] = source["id"]
            return _compile_profile(data, root, files)
    return _compile_profile(data)


def _compile_profile(data, root_dir=None, file_ids=None):
    import pyslang as slang
    manager = slang.SourceManager()
    opts = slang.ast.CompilationOptions()
    opts.topModules = set(data["tops"])
    opts.maxGenerateSteps = 50000
    opts.maxInstanceArray = MAX_NODES
    opts.maxInstanceDepth = 32
    opts.errorLimit = 20
    if len(data["tops"]) != 1 and data["parameters"]:
        raise ValueError("Parameter overrides require a single top")
    opts.paramOverrides = [f'{data["tops"][0]}.{k}={v}' for k, v in data["parameters"].items()]
    pre = slang.parsing.PreprocessorOptions()
    pre.predefines = [f"{k}={v}" for k, v in data["defines"].items()]
    pre.maxIncludeDepth = 32 if root_dir else 0
    if root_dir:
        pre.additionalIncludePaths = [str(root_dir / model_loader_path(p)) for p in data["includeDirs"]]
    bag = slang.Bag()
    bag.compilationOptions = opts
    bag.preprocessorOptions = pre
    compilation = slang.ast.Compilation(bag)
    if root_dir:
        paths = [str(root_dir / model_loader_path(s["path"])) for s in data["sources"]]
        tree = slang.syntax.SyntaxTree.fromFiles(paths, manager, bag)
    else:
        buffers = [manager.assignText(s["id"], s["text"]) for s in data["sources"]]
        tree = slang.syntax.SyntaxTree.fromBuffers(buffers, manager, bag)
    compilation.addSyntaxTree(tree)
    root = compilation.getRoot()
    diagnostics = list(compilation.getAllDiagnostics())
    errors = [d for d in diagnostics if d.isError()]
    type_names = set()
    if errors:
        def note_type(node):
            if node.kind == slang.syntax.SyntaxKind.NamedType:
                start = node.sourceRange.start
                type_names.add((start.buffer.id, start.offset))
        tree.root.visit(note_type)
    unresolved = _unresolved(slang, manager, errors, file_ids, type_names) if errors else []
    # ELAB-D06: only an unresolved package or typedef keeps the rest of the hierarchy usable (partial).
    # An unknown module (ELAB-D07: no invented blackbox ports), any other error, or reaching the
    # error limit still fails the whole run.
    partial = (bool(errors) and len(unresolved) == len(errors) and len(errors) < opts.errorLimit
               and all(u["kind"] in ("package", "typedef") for u in unresolved))
    if errors and not partial:
        return dict(status="error", diagnostics=slang.DiagnosticEngine.reportAll(manager, errors[:20])[:16000],
                    items=[], truncated=False, unresolved=unresolved,
                    errorCount=len(errors), errorsTruncated=len(errors) >= opts.errorLimit)
    from sv_provenance import macro_tokens
    provenance = macro_tokens(tree, manager, data["sources"] + data.get("includes", []), file_ids)
    rows, port_count, unselected, unselected_truncated = [], 0, [], False
    drivers = {}
    # A partial result stays marked partial even when a limit also stops the walk.
    carried = dict(partial=True, unresolved=unresolved, errorCount=len(errors), errorsTruncated=False) if partial else {}
    scopes = (slang.ast.InstanceSymbol, slang.ast.GenerateBlockArraySymbol,
              slang.ast.GenerateBlockSymbol, slang.ast.InstanceArraySymbol)
    def descendants(scope, depth, parent, segs, parent_segments):
        return [(child, depth, parent, segs, parent_segments) for child in scope if isinstance(child, scopes)]
    pending = [(inst, 0, None, (), None) for inst in reversed(root.topInstances)]
    while pending and len(rows) < MAX_NODES:
        symbol, depth, parent, segs, parent_segments = pending.pop()
        if depth > 32:
            return dict(status="limit", diagnostics="Hierarchy depth exceeded", items=rows, truncated=True, **carried)
        if isinstance(symbol, slang.ast.InstanceSymbol):
            path = symbol.hierarchicalPath
            definition = symbol.definition
            own = _instance_segments(symbol, segs)
            loc = definition.location
            ports = [p for p in symbol.body.portList if isinstance(p, slang.ast.PortSymbol)]
            port_count += min(len(ports), 100)
            if port_count > 100000:
                return dict(status="limit", diagnostics="Port budget exceeded", items=rows, truncated=True, **carried)
            connections, connection_evidence = _connection_evidence(slang, symbol, manager)
            filename = str(manager.getFileName(loc))
            artifact = (file_ids or {}).get(_key(filename), filename if not root_dir else None)
            rows.append(dict(path=path, parent=parent, parentSegments=parent_segments, module=definition.name,
                artifactId=artifact, line=manager.getLineNumber(loc),
                parameters={p.name: str(p.value)[:256] for p in symbol.body.parameters
                            if not isinstance(p, slang.ast.TypeParameterSymbol)},
                ports=[dict(name=p.name, type=str(p.type)[:256], direction=str(p.direction),
                            width=dict(resolved=_width(p), expression=_declared_text(p)))
                       for p in ports[:100]], portCount=len(ports),
                connections=connections, connectionEvidence=connection_evidence,
                connectionsTruncated=connection_evidence.get("reason") == "connection_limit",
                pathSegments=list(own),
                definitionRef=("%s#%s" % (artifact, definition.name)) if artifact else None,
                parameterBindings=_parameter_bindings(slang, symbol, depth, data["parameters"], manager,
                                                      file_ids, root_dir),
                processes=_processes(slang, symbol, manager, file_ids, root_dir),
                active=True))
            _collect_drivers(slang, symbol.body, path, drivers, manager)
            pending.extend(reversed(descendants(symbol.body, depth + 1, path, own, list(own))))
        elif isinstance(symbol, slang.ast.GenerateBlockArraySymbol):
            inner = segs + (dict(kind="generate", name=symbol.name or _tail(symbol.hierarchicalPath)),)
            pending.extend((entry, depth + 1, parent, inner, parent_segments) for entry in reversed(list(symbol.entries)))
        elif isinstance(symbol, slang.ast.GenerateBlockSymbol):
            if not symbol.isUninstantiated:
                if symbol.name:
                    inner = segs + (dict(kind="generate", name=symbol.name),)
                else:
                    index = _int(symbol.arrayIndex)
                    inner = segs + ((dict(kind="array_index", name=segs[-1]["name"], index=index),)
                                    if segs and index is not None and segs[-1]["kind"] == "generate" else ())
                pending.extend(reversed(descendants(symbol, depth + 1, parent, inner, parent_segments)))
            elif len(unselected) >= MAX_NODES:
                unselected_truncated = True
            else:
                # A branch the selected parameters/defines did not elaborate. It is listed apart
                # and never gets instances, so it cannot be mistaken for selected hierarchy.
                loc = symbol.location
                filename = str(manager.getFileName(loc))
                unselected.append(dict(path=symbol.hierarchicalPath, parent=parent, name=symbol.name or None,
                    artifactId=(file_ids or {}).get(_key(filename), filename if not root_dir else None),
                    line=manager.getLineNumber(loc)))
        elif isinstance(symbol, slang.ast.InstanceArraySymbol):
            # arrayPath contains offsets; range.lower gives the declared index.
            name = symbol.name or (segs[-1]["name"] if segs else _tail(symbol.hierarchicalPath))
            inner = segs + (dict(kind="instance", name=name),) if symbol.name else segs
            children = list(symbol.elements)
            low = symbol.range.lower
            pending.extend((child, depth + 1, parent,
                            inner + (dict(kind="array_index", name=name, index=low + i),), parent_segments)
                           for i, child in reversed(list(enumerate(children))))
    result = dict(status=("partial" if partial else "elaborated") if not pending else "limit",
                  diagnostics=slang.DiagnosticEngine.reportAll(manager, errors[:20])[:16000] if partial else "",
                  items=rows, truncated=bool(pending), warnings=len(diagnostics), unselected=unselected,
                  unselectedTruncated=unselected_truncated)
    result.update(carried)
    result["macroProvenance"] = provenance
    if not pending:
        result["drivers"] = [dict(signal=sig, **_driver_summary(found)) for sig, found in drivers.items()
                             if len({d["id"] for d in found}) > 1]
    return result


def _tail(path):
    return path.rpartition(".")[2]


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _instance_segments(symbol, segs):
    """Structured pathSegments of one instance. An array element already carries its declared index
    from the enclosing InstanceArraySymbol; arrayPath holds offsets for every dimension, so it is not read here."""
    if not symbol.name:
        return segs
    return segs + (dict(kind="instance", name=symbol.name),)


def _bounded(text):
    """Text as given, or None when it exceeds the limit: a cut value would look like a resolved one."""
    return text if len(text) <= 256 else None


def _parameter_bindings(slang, symbol, depth, profile_parameters, manager, file_ids, root_dir):
    """Raw parameterBinding rows from the frontend's resolved parameters.

    source is set only where the frontend evidences it: a top-level parameter the profile names (passed as
    paramOverrides, which slang does not flag as overridden) is profile_override; an override on a non-top instance
    is instance_override; a parameter not flagged as overridden whose value equals its own initializer is default.
    A localparam has no rule in the spec, and a defparam changes the value without a flag, so both are unknown with
    no value. expressionSpan is given only where the span is the adopted expression."""
    rows = []
    for p in symbol.body.parameters:
        is_type = isinstance(p, slang.ast.TypeParameterSymbol)
        init = None if is_type else p.initializer
        if is_type:
            type_text = _bounded(str(p.targetType.type))
            value = type_text
            adopted = p.declaredType.typeSyntax.sourceRange
        else:
            type_text = _bounded(str(p.type))
            value = None if p.value is None else _bounded(str(p.value))
            adopted = init.sourceRange if init is not None else None
        initial = getattr(init, "constant", None) if init is not None else None
        if p.isLocalParam:
            source = None
        elif depth == 0 and p.name in profile_parameters:
            source = "profile_override"
        elif p.isOverridden:
            source = None if depth == 0 else "instance_override"
        elif is_type or (value is not None and initial is not None and _bounded(str(initial)) == value):
            source = "default"
        else:
            source = None
        span = None
        if source in ("default", "instance_override") and adopted is not None:
            rng = adopted
            filename = str(manager.getFileName(rng.start))
            span = dict(artifactId=(file_ids or {}).get(_key(filename), filename if not root_dir else None),
                        line=manager.getLineNumber(rng.start), start=rng.start.offset, end=rng.end.offset)
        resolved = source is not None and value is not None
        rows.append(dict(parameterRef=p.name, source=source, typeRef=type_text, expressionSpan=span,
                         resolution="resolved" if resolved else "unknown",
                         **({"value": value} if resolved else {}),
                         local=bool(p.isLocalParam)))
    return rows


def _processes(slang, symbol, manager, file_ids, root_dir):
    """Assignment records of one instance's own body; child instances have their own rows."""
    import elaborated_design

    def locate(position):
        filename = str(manager.getFileName(position))
        return dict(artifactId=(file_ids or {}).get(_key(filename), filename if not root_dir else None),
                    line=manager.getLineNumber(position))
    return elaborated_design.process_records(slang, [symbol.body], manager.getSourceText, locate)


def _width(node):
    try:
        if node.type.isUnpackedArray:
            return None
        return int(node.type.bitWidth)
    except Exception:
        return None


def _declared_text(port):
    """Source text of the port's declared type plus its unpacked dimensions, which follow the declarator name.
    None when the declarator text does not start with the name, since the dimensions then cannot be isolated."""
    try:
        symbol = port.internalSymbol
        base = str(symbol.declaredType.typeSyntax).strip()
        declarator = str(symbol.syntax).strip()
        if not declarator.startswith(symbol.name):
            return None
        dims = declarator[len(symbol.name):].strip()
        return _bounded(" ".join(part for part in (base, dims) if part))
    except Exception:
        return None


_FORMS = {"Concatenation": "concatenation", "NamedValue": "signal", "ElementSelect": "select",
          "RangeSelect": "select", "Replication": "replication", "IntegerLiteral": "literal"}


def _connection_styles(syntax):
    """Per-port connection style from the written instance syntax: ordered list and named map."""
    ordered, named, wildcard = [], {}, False
    for node in getattr(syntax, "connections", []) or []:
        kind = type(node).__name__
        if kind in ("OrderedPortConnectionSyntax", "EmptyPortConnectionSyntax"):
            ordered.append("positional")
        elif kind == "NamedPortConnectionSyntax":
            implicit = re.fullmatch(r"\.\s*[^\s(]+", str(node).strip()) is not None
            named[node.name.valueText] = "implicit_name" if implicit else "named"
        elif kind == "WildcardPortConnectionSyntax":
            wildcard = True
    return ordered, named, wildcard


def _named_signals(slang, expr):
    """Width and declared packed range of each named signal an actual expression reads."""
    found = {}

    def visitor(node):
        if isinstance(node, slang.ast.NamedValueExpression):
            symbol = node.symbol
            entry = dict(width=_width(symbol))
            declared = getattr(symbol, "declaredType", None)
            typ = getattr(declared, "type", None)
            if typ is not None and (typ.isUnpackedArray or (typ.isPackedArray and typ.elementType.isPackedArray)):
                entry["shape"] = "unsupported"
            elif typ is not None and typ.hasFixedRange:
                entry.update(left=typ.fixedRange.left, right=typ.fixedRange.right)
            found[symbol.name] = entry
    expr.visit(visitor)
    return found


def _connection_evidence(slang, instance, manager):
    """Keep extraction failure and truncation distinct from an empty port list."""
    try:
        count = len(instance.portConnections)
        rows = _connections(slang, instance, manager)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return [], dict(state="unknown", total=None, reason="connection_extraction_failed")
    return rows, dict(state="partial" if len(rows) < count else "complete", total=count,
                      reason="connection_limit" if len(rows) < count else None)


def _connections(slang, instance, manager):
    """Per-port connection rows; widths and conversion come from the frontend's typed expressions."""
    ordered, named, wildcard = _connection_styles(instance.syntax)
    conns = list(instance.portConnections)
    rows = []
    for index, conn in enumerate(conns[:CONNECTION_LIMIT]):
        port = conn.port
        name = port.name
        style = named.get(name) or (ordered[index] if index < len(ordered) else None) \
            or ("implicit_all" if wildcard else "omitted")
        direction = str(getattr(port, "direction", ""))
        row = dict(port=name, style=style, direction=direction, state="unconnected", formKind=None,
                   actualWidth=None, formalWidth=None, conversion=None)
        if isinstance(port, slang.ast.InterfacePortSymbol):
            iface = conn.ifaceConn
            modport = iface[1] if isinstance(iface, tuple) and len(iface) > 1 else None
            iface = iface[0] if isinstance(iface, tuple) else iface
            row.update(state="connected" if iface is not None else "unconnected", formKind="interface",
                       modport=getattr(modport, "name", None) or None)
            rows.append(row)
            continue
        expr = conn.expression
        row["formalWidth"] = _width(port)
        if expr is not None:
            actual = expr
            if "Assignment" in str(expr.kind):
                actual = expr.left
            while "Conversion" in str(actual.kind) and getattr(actual, "isImplicit", True):
                actual = actual.operand
            invalid = bool(actual.type.isError)
            row.update(state="unresolved" if invalid else "connected", actualWidth=_width(actual),
                       formKind=_FORMS.get(str(actual.kind).split(".")[-1], "expression"))
            try:
                rng = actual.sourceRange
                text = actual.syntax
                text = str(text).strip() if text is not None else \
                    manager.getSourceText(rng.start.buffer)[rng.start.offset:rng.end.offset].strip()
                row.update(actualText=text, actualSpan=dict(start=rng.start.offset, end=rng.end.offset))
            except Exception:
                row["state"] = "unresolved"
            row["signals"] = _named_signals(slang, actual)
            a, f = row["actualWidth"], row["formalWidth"]
            if a is None or f is None or "InOut" in direction:
                row["conversion"] = "none" if a == f and a is not None else "unknown"
            else:
                src, dst, typ = (f, a, port.type) if "Out" in direction and "In" not in direction else (a, f, actual.type)
                if src == dst:
                    row["conversion"] = "none"
                elif src < dst:
                    row["conversion"] = "sign_extend" if getattr(typ, "isSigned", False) else "zero_extend"
                else:
                    row["conversion"] = "truncate"
            row["widthMismatch"] = a is not None and f is not None and a != f
        rows.append(row)
    return rows


def _collect_drivers(slang, scope, path, drivers, manager):
    """Structural driver records per target signal; bit overlap and ordering are not examined."""
    for child in scope:
        kind = None
        if isinstance(child, slang.ast.ContinuousAssignSymbol):
            kind, assigns = "continuous", [child.assignment]
        elif isinstance(child, slang.ast.ProceduralBlockSymbol):
            kind, assigns = "procedural", []

            def found(node, assigns=assigns):
                if isinstance(node, slang.ast.AssignmentExpression):
                    assigns.append(node)
            child.visit(found)
        elif isinstance(child, slang.ast.GenerateBlockSymbol) and not child.isUninstantiated:
            _collect_drivers(slang, child, path, drivers, manager)
            continue
        elif isinstance(child, slang.ast.GenerateBlockArraySymbol):
            for entry in child.entries:
                _collect_drivers(slang, entry, path, drivers, manager)
            continue
        if kind is None:
            continue
        line = manager.getLineNumber(child.location)
        targets = {}
        for node in assigns:
            try:
                ref = node.left.getSymbolReference()
            except Exception:
                ref = None
            if ref is not None:
                targets.setdefault(ref.hierarchicalPath, set()).add(_assignment_kind(node, kind))
        for target in sorted(targets):
            drivers.setdefault(target, []).append(
                dict(id=(kind, line, manager.getColumnNumber(child.location)), kind=kind, line=line,
                     assignments=sorted(targets[target])))


def _assignment_kind(node, kind):
    if kind == "continuous":
        return "continuous"
    return "nonblocking" if node.isNonBlocking else "blocking"


def _driver_summary(found):
    kinds = sorted({d["kind"] for d in found})
    return dict(kind=kinds[0] if len(kinds) == 1 else "mixed", count=len({d["id"] for d in found}),
                lines=sorted(d["line"] for d in found), structural=True, overlap="unknown",
                assignments=sorted({a for d in found for a in d["assignments"]}))


PROFILE_PARTS = ("profileId", "tops", "defines", "parameters", "includeDirs", "languageMode", "toolMode")


def require_same_profile(*profiles):
    """Reject combining results elaborated under different profiles or source text; names the parts that differ."""
    records = [dict(configDigest=config_digest(p), configParts=config_parts(p)) for p in profiles]
    require_parts(records, PROFILE_PARTS + ("sources", "includes"))
    if any(r["configDigest"] != records[0]["configDigest"] for r in records):
        raise ValueError("Profile mismatch: parser")
    return True


def require_same_record(*records):
    """Refuse stored results of a different profile. A changed source text is a new version, see invalidated_by."""
    return require_parts(records, PROFILE_PARTS)


def same_declared_profile(first, second):
    """Compare the requested profiles, retaining define and source order."""
    try:
        def declared(model):
            return json.dumps([model.profile, model.profiles[model.profile]], ensure_ascii=False,
                              separators=(",", ":"))
        return declared(first) == declared(second)
    except (AttributeError, KeyError, TypeError):
        return True  # Without evidence of a configuration change, reject a mismatch.


def require_parts(records, keys):
    first = records[0]
    for other in records[1:]:
        parts, now = first.get("configParts") or {}, other.get("configParts") or {}
        if not isinstance(parts, dict) or not isinstance(now, dict) or any(
                not isinstance(parts.get(key), str) or not isinstance(now.get(key), str) for key in keys):
            raise ValueError("Profile mismatch: unknown")
        changed = [key for key in keys if parts.get(key) != now.get(key)]
        if changed:
            raise ValueError("Profile mismatch: " + ",".join(changed))
    return True


def publish(previous, result):
    """Replace the stored result only with a publishable one; see elaborated_design.publish."""
    import elaborated_design
    return elaborated_design.publish(previous, result)


_UNRESOLVED = {"UnknownModule": "module", "UnknownPackage": "package", "UnknownClassOrPackage": "package",
               "UnknownInterface": "interface",
               "UnknownClass": "class", "UnknownMember": "member", "UndeclaredIdentifier": "identifier",
               "UnknownSystemName": "system_name"}


def _unresolved(slang, manager, errors, file_ids=None, type_names=()):
    """Structured list of unresolved references; other errors stay in the text and errorCount.
    An undeclared identifier written where the syntax holds a type name is a 'typedef'."""
    rows = []
    for diagnostic in errors[:200]:
        match = re.fullmatch(r"DiagCode\((\w+)\)", str(diagnostic.code))
        kind = _UNRESOLVED.get(match[1]) if match else None
        if kind is None:
            continue
        if kind == "identifier" and (diagnostic.location.buffer.id, diagnostic.location.offset) in type_names:
            kind = "typedef"
        message = slang.DiagnosticEngine.reportAll(manager, [diagnostic])
        name = re.search(r"'([^']+)'", message.splitlines()[0] if message else "")
        filename = str(manager.getFileName(diagnostic.location))
        # Staged include builds report temp paths; expose only the registered source ID.
        file = (file_ids or {}).get(_key(filename), None if file_ids else filename)
        rows.append(dict(code=match[1], kind=kind, name=name[1] if name else None, file=file,
                         line=manager.getLineNumber(diagnostic.location)))
    return rows


def config_digest(data):
    """Digest of everything that selects the elaborated design: tops, defines, parameters,
    include dirs and the ordered/included source contents. A change to any of them changes it."""
    import hashlib
    try:
        from importlib.metadata import version
        parser = version("pyslang")
    except Exception:
        parser = None
    canonical = dict(
        profileId=data.get("profileId"), tops=list(data["tops"]), defines=list(data["defines"].items()),
        parameters=list(data["parameters"].items()), includeDirs=list(data["includeDirs"]),
        languageMode=data.get("languageMode"), toolMode=data.get("toolMode"),
        sources=[[s["id"], s["path"], hashlib.sha256(s["text"].encode("utf-8")).hexdigest()] for s in data["sources"]],
        includes=[[s["id"], s["path"], hashlib.sha256(s["text"].encode("utf-8")).hexdigest()] for s in data["includes"]],
        parser=parser)
    raw = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def config_parts(data):
    """Per-part digests of the configuration, stored with a result so a later change can be named."""
    import hashlib

    def part(value):
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def files(rows):
        return [[s["id"], s["path"], hashlib.sha256(s["text"].encode("utf-8")).hexdigest()] for s in rows]
    return dict(profileId=part(data.get("profileId")), tops=part(list(data["tops"])), defines=part(list(data["defines"].items())),
                parameters=part(list(data["parameters"].items())), includeDirs=part(list(data["includeDirs"])),
                languageMode=part(data.get("languageMode")), toolMode=part(data.get("toolMode")),
                sources=part(files(data["sources"])), includes=part(files(data["includes"])))


def invalidated_by(stored, data):
    """Names of the configuration parts that differ from a stored result; [] means the result is still current.
    A stored result without a digest (or without parts) can never be shown as current."""
    if not isinstance(stored, dict) or not isinstance(stored.get("configDigest"), str):
        return ["unknown"]
    parts, now = stored.get("configParts"), config_parts(data)
    if not isinstance(parts, dict) or any(not isinstance(parts.get(key), str) for key in now):
        return ["unknown"]
    if stored["configDigest"] == config_digest(data):
        return [] if all(parts[key] == now[key] for key in now) else ["unknown"]
    changed = sorted(key for key in now if parts.get(key) != now[key])
    return changed or ["parser"]      # digest differs but no listed part does: the parser version changed


def file_digests(data):
    """sha256 of every source and include text by id, stored with a result so a later change can be traced to instances."""
    import hashlib
    return {row["id"]: hashlib.sha256(row["text"].encode("utf-8")).hexdigest() for row in list(data["sources"]) + list(data["includes"])}


def include_reverse(*maps):
    """Build the reverse include graph once for change-impact traversal."""
    reverse = {}
    for edges in maps:
        if isinstance(edges, dict):
            for parent, children in edges.items():
                if isinstance(children, list):
                    for child in children:
                        reverse.setdefault(child, set()).add(parent)
    return reverse


def include_ancestors(reverse, files):
    frontier = list(files)
    seen = set(frontier)
    while frontier:
        for parent in reverse.get(frontier.pop(), ()):
            if parent not in seen:
                seen.add(parent)
                frontier.append(parent)
    return seen


def impact(stored, data):
    """Which stored instances a configuration change can have invalidated (REM-032, ELAB-D02 dependency chain).
    - tops/defines/parameters/includeDirs/parser changed, or no stored digests: every instance (scope 'all').
    - an included file changed: the recorded include graph (`includeEdges`, includer -> included) is followed to the source
      files that include it, directly or transitively; their instances are affected. Without a stored/current graph, or when
      no includer defines an instance, every instance (scope 'all').
    - only source files changed: the instances whose definition file changed, plus everything under them (scope 'instances').
      This is a LOWER BOUND (`lowerBound` true): a package, macro, typedef or shared-unit file that other definitions depend
      on is not traced. A changed file that is no instance's definition file (package-only, added, removed) cannot be
      narrowed, so it gives scope 'all'. `connectionPaths` lists the parents (outside the affected subtree) whose port connections
      to a directly changed instance must be re-checked; they stay in `unaffectedPaths` as well (their own text did not change). An item without a recorded definition file counts as affected."""
    changed = invalidated_by(stored, data)
    if not changed:
        return dict(scope="none", changedParts=[], changedFiles=[], affectedPaths=[], unaffectedPaths=[])
    items = [row for row in (stored.get("items") or []) if isinstance(row, dict) and isinstance(row.get("path"), str)]
    everything = dict(scope="all", changedParts=changed, changedFiles=[], affectedPaths=[row["path"] for row in items],
                      unaffectedPaths=[])
    old, now = stored.get("fileDigests"), file_digests(data)
    if any(part not in ("sources", "includes") for part in changed) or not isinstance(old, dict):
        return everything
    files = sorted(key for key in set(old) | set(now) if old.get(key) != now.get(key))
    if not files:     # order/path-only change (filelist order, include order): no file to trace from, so no narrowing
        return everything
    owners = {row.get("artifactId") for row in items}
    edge_maps = [m for m in (stored.get("includeEdges"), data.get("includeEdges")) if isinstance(m, dict)]
    reverse = include_reverse(*edge_maps)
    # A changed file must itself define an instance or be reached by an include chain that ends in one; otherwise it
    # cannot be narrowed (e.g. a package-only file, or an include whose includers define no instance). Judged per file.
    if "includes" in changed and not (isinstance(stored.get("includeEdges"), dict) and isinstance(data.get("includeEdges"), dict)):
        return dict(everything, changedFiles=files)
    traced = set()
    for file in files:
        reached = include_ancestors(reverse, [file])
        if not reached & owners:
            return dict(everything, changedFiles=files)
        traced |= reached
    keys = [identity(row) for row in items]
    index = {key: i for i, key in enumerate(keys)}
    by_path = {row["path"]: i for i, row in enumerate(items)}
    direct = {keys[i] for i, row in enumerate(items) if row.get("artifactId") is None or row.get("artifactId") in traced}
    hit = {i for i, key in enumerate(keys) if any(_under(key, root) for root in direct)}

    def parent_of(i):
        """Nearest enclosing instance. Structured rows use the longest identity prefix; a legacy row without
        pathSegments falls back to its recorded parent, then to the nearest known display-path ancestor."""
        key = keys[i]
        if key[0] != "path":
            for cut in range(len(key) - 1, 0, -1):
                if key[:cut] in index:
                    return index[key[:cut]]
            return None
        recorded = items[i].get("parent")
        if isinstance(recorded, str) and recorded in by_path:
            return by_path[recorded]
        path = items[i]["path"]
        while "." in path:
            path = path.rpartition(".")[0]
            if path in by_path:
                return by_path[path]
        return None
    # The parent of a directly changed instance is not itself changed, but the port connections it makes to that instance
    # (names, widths, directions) are checked against the changed definition: list them apart from the changed subtree.
    parents = {parent_of(i) for i, key in enumerate(keys) if key in direct} - {None}
    connection = [items[i]["path"] for i in sorted(parents) if i not in hit]
    return dict(scope="instances", lowerBound=True, changedParts=changed, changedFiles=files,
                affectedPaths=[items[i]["path"] for i in range(len(items)) if i in hit],
                connectionPaths=connection,
                unaffectedPaths=[items[i]["path"] for i in range(len(items)) if i not in hit])


def identity(row):
    """Structured identity of an elaborated instance row. Only a row without pathSegments (a legacy result) is
    identified by its display path, since that is all it has."""
    segments = row.get("pathSegments")
    if (isinstance(segments, list) and segments and all(
            isinstance(s, dict) and isinstance(s.get("kind"), str) and isinstance(s.get("name"), str) for s in segments)):
        return tuple((s["kind"], s["name"], s.get("index")) for s in segments)
    return ("path", row["path"])


def _under(key, root):
    """True when the instance `key` is `root` or one of its descendants. Legacy and structured identities never match."""
    if key[0] == "path" or root[0] == "path":
        return key[0] == root[0] and (key[-1] == root[-1] or key[-1].startswith(root[-1] + "."))
    return key[:len(root)] == root


def run(model, cancel_event=None, baseline=None):
    from source_index import IndexCancelled
    data = payload(model, cancel_event=cancel_event)
    import security_confidentiality
    command = security_confidentiality.check_external_args(
        [sys.executable, str(Path(__file__).resolve()), "--worker"],
        {sys.executable: {str(Path(__file__).resolve()), "--worker"}})
    if cancel_event is None:
        process = subprocess.run(command, input=json.dumps(data), capture_output=True,
                                 text=True, encoding="utf-8", timeout=20)
    else:
        if cancel_event.is_set():
            raise IndexCancelled("Elaboration canceled")
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, encoding="utf-8") as process:
            deadline = time.monotonic() + 20
            input_data = json.dumps(data)
            try:
                while True:
                    if cancel_event.is_set():
                        raise IndexCancelled("Elaboration canceled")
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(command, 20)
                    try:
                        stdout, _ = process.communicate(input=input_data, timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        input_data = None
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate()
    if process.returncode:
        raise ValueError("Elaboration worker failed")
    result = json.loads(process.stdout if cancel_event is None else stdout)
    result["configDigest"] = config_digest(data)
    result["configParts"] = config_parts(data)
    result["fileDigests"] = file_digests(data)
    result["includeEdges"] = data.get("includeEdges", {})
    result["profileId"] = model.profile
    if baseline is not None and baseline.get("status") != "error":
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Elaboration canceled")
        try:
            import elaborated_design
            import rtl_semantic_store
            result["_impact"] = elaborated_design.change_impact(baseline, data, current_items=result["items"],
                                                                traces=rtl_semantic_store.trace_candidates(model))
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            # An unavailable comparison must not discard a successful elaboration.
            pass
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--project")
    parser.add_argument("--profile")
    args = parser.parse_args()
    if args.worker:
        try:
            result = compile_profile(json.load(sys.stdin))
        except Exception as exc:
            result = dict(status="error", diagnostics=str(exc)[:2000], items=[], truncated=False)
    else:
        import model_loader
        if not args.project:
            parser.error("--project is required")
        model = model_loader.load(args.project, args.profile)
        if model.fatal:
            parser.error("Invalid project")
        result = run(model)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
