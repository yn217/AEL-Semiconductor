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
    return dict(sources=sources, tops=profile["topModules"], defines=profile["defines"],
                parameters=profile["parameterOverrides"], includes=includes, includeDirs=include_dirs,
                hasIncludes=has_includes, includeEdges={k: sorted(v) for k, v in sorted(edges.items())})


def model_loader_path(value):
    """Only portable project-relative paths can be staged."""
    path = PurePosixPath(value.replace("\\", "/"))
    if (path.is_absolute() or PureWindowsPath(value).anchor or ".." in path.parts
            or ":" in value or "\0" in value):
        raise ValueError("Unsafe compilation path")
    return str(path)


def _key(path):
    """pyslang may report a path relative to the CWD when the file is on the CWD's drive."""
    return os.path.normcase(os.path.abspath(str(path)))


def compile_profile(data):
    if data.get("includes") or data.get("hasIncludes"):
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
    rows, port_count, unselected, unselected_truncated = [], 0, [], False
    # A partial result stays marked partial even when a limit also stops the walk.
    carried = dict(partial=True, unresolved=unresolved, errorCount=len(errors), errorsTruncated=False) if partial else {}
    scopes = (slang.ast.InstanceSymbol, slang.ast.GenerateBlockArraySymbol,
              slang.ast.GenerateBlockSymbol, slang.ast.InstanceArraySymbol)
    def descendants(scope, depth, parent):
        return [(child, depth, parent) for child in scope if isinstance(child, scopes)]
    pending = [(inst, 0, None) for inst in reversed(root.topInstances)]
    while pending and len(rows) < MAX_NODES:
        symbol, depth, parent = pending.pop()
        if depth > 32:
            return dict(status="limit", diagnostics="Hierarchy depth exceeded", items=rows, truncated=True, **carried)
        if isinstance(symbol, slang.ast.InstanceSymbol):
            path = symbol.hierarchicalPath
            definition = symbol.definition
            loc = definition.location
            ports = [p for p in symbol.body.portList if isinstance(p, slang.ast.PortSymbol)]
            port_count += min(len(ports), 100)
            if port_count > 100000:
                return dict(status="limit", diagnostics="Port budget exceeded", items=rows, truncated=True, **carried)
            filename = str(manager.getFileName(loc))
            artifact = (file_ids or {}).get(_key(filename), filename if not root_dir else None)
            rows.append(dict(path=path, parent=parent, module=definition.name,
                artifactId=artifact, line=manager.getLineNumber(loc),
                parameters={p.name: str(p.value)[:256] for p in symbol.body.parameters},
                ports=[dict(name=p.name, type=str(p.type)[:256], direction=str(p.direction))
                       for p in ports[:100]], portCount=len(ports)))
            pending.extend(reversed(descendants(symbol.body, depth + 1, path)))
        elif isinstance(symbol, slang.ast.GenerateBlockArraySymbol):
            pending.extend((entry, depth + 1, parent) for entry in reversed(list(symbol.entries)))
        elif isinstance(symbol, slang.ast.GenerateBlockSymbol):
            if not symbol.isUninstantiated:
                pending.extend(reversed(descendants(symbol, depth + 1, parent)))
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
            pending.extend((child, depth + 1, parent) for child in reversed(list(symbol.elements)))
    result = dict(status=("partial" if partial else "elaborated") if not pending else "limit",
                  diagnostics=slang.DiagnosticEngine.reportAll(manager, errors[:20])[:16000] if partial else "",
                  items=rows, truncated=bool(pending), warnings=len(diagnostics), unselected=unselected,
                  unselectedTruncated=unselected_truncated)
    result.update(carried)
    return result


_UNRESOLVED = {"UnknownModule": "module", "UnknownPackage": "package", "UnknownInterface": "interface",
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
        tops=list(data["tops"]), defines=dict(sorted(data["defines"].items())),
        parameters=dict(sorted(data["parameters"].items())), includeDirs=list(data["includeDirs"]),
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
    return dict(tops=part(list(data["tops"])), defines=part(dict(sorted(data["defines"].items()))),
                parameters=part(dict(sorted(data["parameters"].items()))), includeDirs=part(list(data["includeDirs"])),
                sources=part(files(data["sources"])), includes=part(files(data["includes"])))


def invalidated_by(stored, data):
    """Names of the configuration parts that differ from a stored result; [] means the result is still current.
    A stored result without a digest (or without parts) can never be shown as current."""
    if not isinstance(stored, dict) or not isinstance(stored.get("configDigest"), str):
        return ["unknown"]
    if stored["configDigest"] == config_digest(data):
        return []
    parts, now = stored.get("configParts"), config_parts(data)
    if not isinstance(parts, dict):
        return ["unknown"]
    changed = sorted(key for key in now if parts.get(key) != now[key])
    return changed or ["parser"]      # digest differs but no listed part does: the parser version changed


def file_digests(data):
    """sha256 of every source and include text by id, stored with a result so a later change can be traced to instances."""
    import hashlib
    return {row["id"]: hashlib.sha256(row["text"].encode("utf-8")).hexdigest() for row in list(data["sources"]) + list(data["includes"])}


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
    def includers(file):
        return {a for m in edge_maps for a, bs in m.items() if isinstance(bs, list) and file in bs}
    def closure(file):
        seen, frontier = {file}, [file]
        while frontier:
            for parent in includers(frontier.pop()):
                if parent not in seen:
                    seen.add(parent); frontier.append(parent)
        return seen
    # A changed file must itself define an instance or be reached by an include chain that ends in one; otherwise it
    # cannot be narrowed (e.g. a package-only file, or an include whose includers define no instance). Judged per file.
    if "includes" in changed and not (isinstance(stored.get("includeEdges"), dict) and isinstance(data.get("includeEdges"), dict)):
        return dict(everything, changedFiles=files)
    traced = set()
    for file in files:
        reached = closure(file)
        if not reached & owners:
            return dict(everything, changedFiles=files)
        traced |= reached
    direct = {row["path"] for row in items if row.get("artifactId") is None or row.get("artifactId") in traced}
    affected = [row["path"] for row in items
                if any(row["path"] == root or row["path"].startswith(root + ".") for root in direct)]
    hit = set(affected)
    # The parent of a directly changed instance is not itself changed, but the port connections it makes to that instance
    # (names, widths, directions) are checked against the changed definition: list them apart from the changed subtree.
    known = {row["path"] for row in items}
    def parent_of(row):
        """The nearest enclosing instance, as the worker recorded it (generate blocks and escaped names contain dots, so
        the path text cannot be split); an older stored row without it falls back to the nearest known ancestor."""
        if isinstance(row.get("parent"), str) and row["parent"] in known:
            return row["parent"]
        path = row["path"]
        while "." in path:
            path = path.rpartition(".")[0]
            if path in known:
                return path
        return None
    parents = {parent_of(row) for row in items if row["path"] in direct} - {None}
    connection = [row["path"] for row in items if row["path"] in parents and row["path"] not in hit]
    return dict(scope="instances", lowerBound=True, changedParts=changed, changedFiles=files, affectedPaths=affected,
                connectionPaths=connection,
                unaffectedPaths=[row["path"] for row in items if row["path"] not in hit])


def run(model, cancel_event=None, baseline=None):
    from source_index import IndexCancelled
    data = payload(model, cancel_event=cancel_event)
    command = [sys.executable, str(Path(__file__).resolve()), "--worker"]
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
    if baseline is not None and baseline.get("status") != "error":
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Elaboration canceled")
        try:
            result["_impact"] = impact(baseline, data)
        except (ValueError, KeyError, TypeError, OSError):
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
