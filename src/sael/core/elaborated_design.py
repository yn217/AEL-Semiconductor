"""docs/92 8.2 pipeline: per-stage status, include cycle check and snapshot publication gate.

Only stages the existing compile result can evidence are reported "done"; the rest are
"unsupported" and never inferred from other stages.

Also (docs/92 8.3): instance identity and parameter bindings for elaborated designs.
Input is the frontend's elaboration result; nothing here ranks parameter sources
or infers values the frontend did not report.

Also (docs/92 8.5): change impact stages and re-resolution candidates for vanished instances.

Also (docs/92 8.4): connection and dependency normalization over already-extracted
instance and process data; anything the rules cannot decide is "unknown"/"unsupported".
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

import elaboration
from hierarchy import signal_range
from semiconductor_ir import IRError, declared_range, index_to_offset, offset_to_index

STAGES = (
    (1, "include_resolution"), (2, "preprocess_macro_spans"), (3, "syntax_parse"),
    (4, "package_typedef_parameter"), (5, "instance_expansion"), (6, "generate_bind_interface"),
    (7, "connection_normalization"), (8, "process_dependencies"), (9, "publish"),
)
UNSUPPORTED = {2: "macro definition/call/expansion span mapping is not produced",
               7: "port actual to Connection normalization is not produced",
               8: "process and read/write/control dependency extraction is not produced"}
PARTIAL = {2: "macro definition and call spans only; expansion span mapping is not produced",
           7: "per-port actual form, widths and conversion from the frontend, converted by connection_ir to the 89 Connection shape (declared-range offsets and process-level dependencies not complete)",
           8: "multiple-driver structure only; read/control dependencies are not extracted"}

_DIRECTIVES = re.compile(
    r'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|"(?:\\[\s\S]|[^"\\])*(?:"|\Z)|\\[^\s]+|`[A-Za-z_][A-Za-z0-9_$]*')
_NOT_CALLS = {"ifdef", "ifndef", "else", "elsif", "endif", "define", "undef", "include", "undefineall",
              "timescale", "resetall", "celldefine", "endcelldefine", "default_nettype", "line", "pragma",
              "begin_keywords", "end_keywords", "unconnected_drive", "nounconnected_drive"}


def resolve_include(root, parent, name, include_dirs=()):
    """Resolve an include name to a project-root-relative POSIX path; anything outside the root is rejected."""
    root = Path(root).resolve()
    for base in [parent, *include_dirs]:
        candidate = elaboration.model_loader_path(str(PurePosixPath(base) / elaboration.model_loader_path(name)))
        actual = (root / candidate).resolve()
        if root != actual and root not in actual.parents:
            raise ValueError("Include resolves outside the project root: " + name)
        if actual.is_file():
            return actual.relative_to(root).as_posix()
    raise ValueError("Include not found inside the project root: " + name)


def resolve_filelist(root, text):
    """Ordered project-relative source paths from a filelist: one path per line, blank and // lines skipped.
    Option lines (+incdir+, -f, ...) are not interpreted because the spec does not define them."""
    root = Path(root).resolve()
    paths, unsupported = [], []
    for number, line in enumerate(text.splitlines(), 1):
        entry = line.split("//", 1)[0].strip()
        if not entry:
            continue
        if entry[0] in "+-":
            unsupported.append(dict(line=number, text=entry))
            continue
        relative = elaboration.model_loader_path(entry)
        actual = (root / relative).resolve()
        if root not in actual.parents:
            raise ValueError("Filelist entry resolves outside the project root: " + entry)
        if not actual.is_file():
            raise ValueError("Filelist entry not found: " + entry)
        paths.append(actual.relative_to(root).as_posix())
    return dict(sources=paths, unsupported=unsupported)


def macro_spans(text):
    """Macro definition and call spans (1-based line, column, offsets) in one source text.
    A call with no earlier definition in the same text is 'unknown', never resolved by guessing
    (it may come from an include or a command-line define). Expansion spans are not produced."""
    definitions, calls, defined = [], [], set()
    for token in _DIRECTIVES.finditer(text):
        word = token.group()
        if not word.startswith("`") or len(word) < 2:
            continue
        name = word[1:]
        line = text.count("\n", 0, token.start()) + 1
        column = token.start() - (text.rfind("\n", 0, token.start()) + 1) + 1
        if name == "define":
            target = re.match(r"[ \t]+([A-Za-z_][A-Za-z0-9_$]*)", text[token.end():])
            if target:
                defined.add(target[1])
                start = token.end() + target.start(1)
                definitions.append(dict(name=target[1], line=line, offset=start, end=start + len(target[1])))
        elif name == "undef":
            target = re.match(r"[ \t]+([A-Za-z_][A-Za-z0-9_$]*)", text[token.end():])
            if target:
                defined.discard(target[1])
        elif name not in _NOT_CALLS:
            calls.append(dict(name=name, line=line, column=column, offset=token.start(), end=token.end(),
                              definition="defined" if name in defined else "unknown"))
    return dict(definitions=definitions, calls=calls, expansion="not_produced")


def attach_macro_spans(result, sources):
    """Copy of result with per-source macroSpans; stage 2 then reports partial instead of unsupported."""
    return dict(result, macroSpans={s["id"]: macro_spans(s["text"]) for s in sources})


def quality_problems(result):
    """Validate hierarchy using structured identities; display paths are diagnostic labels."""
    problems, identities, display = [], set(), {}
    items = result.get("items") or []
    if result.get("status") == "elaborated" and not items:
        problems.append(dict(problem="hierarchy_empty"))
    for number, item in enumerate(items):
        path = item.get("path")
        if not isinstance(path, str) or not path:
            problems.append(dict(item=number, problem="path_missing"))
            continue
        key = elaboration.identity(item)
        if key in identities:
            problems.append(dict(item=number, path=path, problem="path_duplicate"))
        identities.add(key)
        display.setdefault(path, []).append(key)
        if item.get("artifactId") is None:
            problems.append(dict(item=number, path=path, problem="artifact_unresolved"))
        evidence = item.get("connectionEvidence")
        if evidence and evidence.get("state") != "complete":
            problems.append(dict(item=number, path=path, problem="connections_incomplete",
                                 reason=evidence.get("reason")))
        line = item.get("line")
        if isinstance(line, bool) or not isinstance(line, int) or line < 1:
            problems.append(dict(item=number, path=path, problem="span_missing"))
    parents = {}
    for item in items:
        if not isinstance(item.get("path"), str) or not item["path"]:
            continue
        parent = item.get("parent")
        segments = item.get("parentSegments")
        if segments is not None:
            key = elaboration.identity(dict(path=parent, pathSegments=segments))
            candidates = [key] if key in identities else []
        else:
            candidates = display.get(parent, []) if parent is not None else []
        if parent is None and segments is None:
            continue
        if not candidates:
            problems.append(dict(path=item["path"], parent=parent, problem="parent_unresolved"))
        elif len(candidates) != 1:
            problems.append(dict(path=item["path"], parent=parent, problem="parent_ambiguous"))
        else:
            parents[repr(elaboration.identity(item))] = [repr(candidates[0])]
    for cycle in include_cycles(parents):
        problems.append(dict(cycle=cycle, problem="parent_cycle"))
    return problems


include_cycles = elaboration.include_cycles


def stage_report(result):
    """Stage list for one compile/run result; missing evidence yields unsupported/unknown, not done."""
    status = result.get("status")
    failed = status in ("error", None)
    unresolved = result.get("unresolved") or []
    cycles = include_cycles(result.get("includeEdges") or {})
    limited = status == "limit" or bool(result.get("truncated"))
    out = []
    for number, name in STAGES:
        row = dict(stage=number, name=name, state="done", reason=None)
        has_connections = any("connections" in i for i in result.get("items") or [])
        evidence = ((number == 2 and "macroSpans" in result) or (number == 7 and has_connections and not failed)
                    or (number == 8 and "drivers" in result))
        provenance = result.get("macroProvenance")
        if number == 2 and provenance is not None and not failed:
            incomplete = provenance.get("truncated") or any(
                not t.get("invocation") or not t.get("origin") for t in provenance["tokens"])
            row.update(state="partial" if incomplete else "done",
                       reason="Some macro origins are unavailable or truncated" if incomplete else None)
        elif number in UNSUPPORTED and evidence:
            row.update(state="partial", reason=PARTIAL[number])
        elif number in UNSUPPORTED:
            row.update(state="unsupported", reason=UNSUPPORTED[number])
        elif number == 1 and cycles:
            row.update(state="failed", reason="include cycle", cycles=cycles)
        elif number == 1 and "includeEdges" not in result:
            row.update(state="unknown", reason="include graph not evidenced")
        elif number == 3 and failed:
            row.update(state="failed", reason=result.get("diagnostics") or "parse failed")
        elif number == 4 and unresolved:
            row.update(state="failed" if failed else "partial", reason="unresolved references",
                       unresolved=unresolved)
        elif number == 4 and failed:
            row.update(state="unknown", reason="not evidenced after failure")
        elif number == 5 and failed:
            row.update(state="failed", reason="no hierarchy")
        elif number == 5 and limited:
            row.update(state="partial", reason=result.get("diagnostics") or "limit reached")
        elif number == 6:
            row.update(state="failed" if failed else "partial",
                       reason="generate if/for selection only; instance array, bind, interface/modport not reported separately",
                       unselected=len(result.get("unselected") or []))
        elif number == 9:
            ok = publishable(result)
            row.update(state="done" if ok else "failed", reason=None if ok else "quality check not met")
        out.append(row)
    return out


def publishable(result):
    """Only a fully elaborated, untruncated result without include cycles and with sound references/spans may become current."""
    return (result.get("status") == "elaborated" and not result.get("truncated") and not result.get("unresolved")
            and not include_cycles(result.get("includeEdges") or {}) and not quality_problems(result))


def failed_scopes(result):
    """Enumerate scopes that did not elaborate."""
    scopes = [dict(kind=u["kind"], name=u.get("name"), file=u.get("file"), line=u.get("line"))
              for u in result.get("unresolved") or []]
    scopes += [dict(kind="include_cycle", cycle=c) for c in include_cycles(result.get("includeEdges") or {})]
    if result.get("status") == "elaborated":
        scopes += [dict(kind="quality", **p) for p in quality_problems(result)]
    if result.get("status") in ("error", "limit"):
        scopes.append(dict(kind="run", status=result["status"], diagnostics=result.get("diagnostics")))
    return scopes


def diagnostic_lists(result, limit=100):
    """Keep unresolved references separate from unselected generate branches."""
    unresolved = result.get("unresolved") or []
    unselected = result.get("unselected") or []
    return dict(configDigest=result.get("configDigest"), configParts=result.get("configParts"),
                unresolved=unresolved[:limit], unresolvedTotal=len(unresolved),
                unresolvedTruncated=bool(result.get("errorsTruncated") or len(unresolved) > limit),
                unselected=unselected[:limit], unselectedTotal=len(unselected),
                unselectedTruncated=bool(result.get("unselectedTruncated") or len(unselected) > limit))


def publish(previous, result):
    """Return (current, outcome). A non-publishable result never replaces the previous snapshot."""
    if publishable(result):
        return result, dict(published=True, failedScopes=[], stages=stage_report(result))
    return previous, dict(published=False, failedScopes=failed_scopes(result),
                          **diagnostic_lists(result),
                          stages=stage_report(result), protected=previous is not None)


PATH_KINDS = ("instance", "generate", "array_index")
PROVENANCE_KEYS = ("profileId", "configDigest", "configParts", "fileDigests", "includeEdges",
                   "parserVersion", "normalizedDigest", "executionEvidence")
PARAM_SOURCES = ("default","instance_override", "profile_override", "derived")
RESOLUTIONS = ("resolved", "unresolved", "unknown")


def _diag(code, where, message):
    return {"code": code, "where": where, "message": message}


def path_segment(raw):
    """Return a normalized pathSegment or None. Names are kept verbatim (escaped identifiers included)."""
    if not isinstance(raw, dict) or raw.get("kind") not in PATH_KINDS:
        return None
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        return None
    seg = {"kind": raw["kind"], "name": name}
    index = raw.get("index")
    if raw["kind"] == "array_index":
        if isinstance(index, bool) or not isinstance(index, int):
            return None
    elif index is not None:
        if isinstance(index, bool) or not isinstance(index, int):
            return None
    if index is not None:
        seg["index"] = index
    return seg


def instance_id(segments, top=None):
    """Stable ID from the structured segments; the display path is never the identity."""
    body = json.dumps({"top": top, "segments": segments}, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "inst-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:24]


def display_path(segments):
    out = ""
    for s in segments:
        if s["kind"] == "array_index":
            out += "[%d]" % s["index"]
        else:
            out += ("." if out else "") + s["name"] + ("[%d]" % s["index"] if "index" in s else "")
    return out


def parameter_binding(raw):
    """Normalize one parameterBinding. Value is kept only when the frontend resolved it."""
    if not isinstance(raw, dict) or not isinstance(raw.get("parameterRef"), str) or not raw["parameterRef"]:
        return None, _diag("parameter-ref-missing", None, "parameterRef is required")
    ref = raw["parameterRef"]
    source = raw.get("source")
    resolution = raw.get("resolution")
    problems = []
    if source is not None and source not in PARAM_SOURCES:
        source = None
        problems.append("source")
    if resolution not in RESOLUTIONS:
        resolution = "unknown"
        problems.append("resolution")
    if source is None and resolution == "resolved":
        resolution = "unknown"
        if "source" not in problems:
            problems.append("source")
    type_ref = raw.get("typeRef")
    if resolution == "resolved" and (not isinstance(type_ref, str) or not type_ref.strip()):
        resolution = "unknown"
        problems.append("typeRef")
    if not isinstance(type_ref, str) or not type_ref.strip():
        type_ref = None
    binding = {
        "parameterRef": ref,
        "source": source,
        "typeRef": type_ref,
        "expressionSpan": raw.get("expressionSpan"),
        "resolution": resolution,
    }
    if resolution == "resolved" and raw.get("value") is not None:
        binding["value"] = raw["value"]
    elif resolution == "resolved":
        binding["resolution"] = "unknown"
        problems.append("value")
    if "expression" in raw:
        binding["expression"] = raw["expression"]
    diag = _diag("parameter-binding-incomplete", ref, "unusable fields: " + ",".join(problems)) if problems else None
    return binding, diag


def _bindings(raw_list, where, diagnostics):
    by_ref, order = {}, []
    for raw in raw_list or []:
        binding, diag = parameter_binding(raw)
        if diag:
            diag["where"] = where
            diagnostics.append(diag)
        if binding is None:
            continue
        ref = binding["parameterRef"]
        if ref not in by_ref:
            order.append(ref)
            by_ref[ref] = [binding]
        else:
            by_ref[ref].append(binding)
    out = []
    for ref in order:
        group = by_ref[ref]
        if len(group) > 1:
            diagnostics.append(_diag("parameter-binding-conflict", where, "multiple adopted values for " + ref + "; not ranked"))
            out.append({"parameterRef": ref, "source": None, "typeRef": group[0]["typeRef"],
                        "expressionSpan": None, "resolution": "unknown", "candidates": group})
        else:
            out.append(group[0])
    return out


def normalize(raw_instances, top=None):
    """Return {instances, inactive, diagnostics}.

    Raw instance: {pathSegments, definitionRef, parameters, active, width?}.
    `active` must be exactly True for an active instance; False goes to
    `inactive` (syntax kept, not active); anything else is reported as unknown.
    """
    diagnostics, instances, inactive, seen = [], [], [], {}
    for n, raw in enumerate(raw_instances or []):
        where = "instances[%d]" % n
        if not isinstance(raw, dict) or not isinstance(raw.get("pathSegments"), list) or not raw["pathSegments"]:
            diagnostics.append(_diag("path-segments-missing", where, "pathSegments is required"))
            continue
        segments = [path_segment(s) for s in raw["pathSegments"]]
        if any(s is None for s in segments):
            diagnostics.append(_diag("path-segment-invalid", where, "kind/name/index invalid"))
            continue
        iid = instance_id(segments, top)
        definition = raw.get("definitionRef")
        item = {
            "instanceId": iid,
            "pathSegments": segments,
            "displayPath": display_path(segments),
            "definitionId": definition if isinstance(definition, str) and definition else None,
            "parameters": _bindings(raw.get("parameters"), where, diagnostics),
        }
        if item["definitionId"] is None:
            diagnostics.append(_diag("definition-unresolved", where, "definition reference not provided"))
        if isinstance(raw.get("ports"), list):
            item["ports"] = raw["ports"]
        if "width" in raw:
            w = raw["width"]
            if (isinstance(w, dict) and type(w.get("resolved")) is int and w["resolved"] > 0
                    and isinstance(w.get("expression"), str) and w["expression"].strip()):
                item["width"] = {"resolved": w["resolved"], "expression": w["expression"]}
            else:
                item["width"] = {"resolved": None, "expression": w.get("expression") if isinstance(w, dict) else None}
                diagnostics.append(_diag("width-unresolved", where, "resolved width and expression required"))
        if iid in seen:
            diagnostics.append(_diag("instance-id-duplicate", where, "same structured path as instances[%d]" % seen[iid]))
            continue
        seen[iid] = n
        active = raw.get("active")
        if active is True:
            instances.append(item)
        elif active is False:
            inactive.append(item)
        else:
            item["activeState"] = "unknown"
            inactive.append(item)
            diagnostics.append(_diag("active-unknown", where, "frontend did not state generate selection; not treated as active"))
    return {"instances": instances, "inactive": inactive, "diagnostics": diagnostics}


def _connection_for_row(row):
    signals = row.get("signals") or {}
    ranges = {name: (s["left"], s["right"]) for name, s in signals.items() if "left" in s}
    widths = {name: s.get("width") for name, s in signals.items()}
    return connection_ir(row, ranges, widths)


def from_result(result, top=None):
    """normalize() over a real elaboration result (elaboration.compile_profile / run).

    Instance rows carry the frontend's pathSegments and parameterBindings; nothing is
    added here. A result that did not elaborate (no items) yields no instances."""
    raw = [dict(pathSegments=row.get("pathSegments"), definitionRef=row.get("definitionRef"),
                parameters=row.get("parameterBindings"), active=row.get("active"), ports=row.get("ports"))
           for row in (result or {}).get("items") or []]
    out = normalize(raw, top)
    out["unselected"] = list((result or {}).get("unselected") or [])
    out["status"] = (result or {}).get("status")
    out["provenance"] = {key: (result or {})[key] for key in PROVENANCE_KEYS if key in (result or {})}
    out["connectionIR"], out["processes"], out["dependencies"] = {}, {}, {}
    for row in (result or {}).get("items") or []:
        segments = [path_segment(s) for s in row.get("pathSegments") or []]
        if segments and None not in segments:
            iid = instance_id(segments, top)
            out["connectionIR"][iid] = [_connection_for_row(c) for c in row.get("connections") or []]
            evidence = row.get("connectionEvidence") or {}
            if evidence.get("state") == "unknown":
                out["diagnostics"].append(_diag("connections-unknown", display_path(segments),
                                                evidence.get("reason") or "connection extraction unavailable"))
            if row.get("connectionsTruncated"):
                out["diagnostics"].append(_diag("connections-truncated", display_path(segments),
                                                "only the first %d port connections are listed" % elaboration.CONNECTION_LIMIT))
            if "processes" in row:
                out["processes"][iid] = [dict(id=p.get("id"), **classify_process(p)) for p in row["processes"]]
                out["dependencies"][iid] = classify_driver_load(row["processes"])
    return out


_IDENT = r"[A-Za-z_][A-Za-z0-9_$]*"
_LITERAL = re.compile(r"(\d+)?'([sS])?([bBoOdDhH])([0-9a-fA-F_xXzZ?]+)|\d+|'[01xXzZ]")
_CAST = re.compile(rf"({_IDENT}|\d+)\s*'\s*\((.*)\)", re.S)
_CALL = re.compile(rf"\$?{_IDENT}(?:::{_IDENT})*\s*\(")
_REPL = re.compile(r"\{\s*([^{},]+?)\s*(\{.*\})\s*\}", re.S)
MAX_DEPTH = 8
MAX_PARTS = 64

PORT_KINDS = {"input": "input", "output": "output", "inout": "inout",
              "ref": "unsupported", "interface": "interface"}
PROCESS_KINDS = {"continuous": "continuous_assign", "blocking": "blocking_assign",
                 "nba": "nonblocking_assign", "alias": "alias"}
EDGE_KINDS = ("EdgeKind.PosEdge", "EdgeKind.NegEdge")


def span(start, end):
    return {"start": start, "end": end}


def _split_top(text, offset=0):
    """Split on top-level commas; yields (text, start, end) with surrounding blanks trimmed."""
    out, level, start = [], 0, 0
    for i, char in enumerate(text + ","):
        if char in "{[(":
            level += 1
        elif char in "}])":
            level -= 1
        elif char == "," and level == 0:
            raw = text[start:i]
            lead = len(raw) - len(raw.lstrip())
            body = raw.strip()
            out.append((body, offset + start + lead, offset + start + lead + len(body)))
            start = i + 1
    return out if level == 0 else None


def parse_connection_list(text, offset=0):
    """Parse the inside of an instance port list into raw connection records."""
    parts = _split_top(text, offset)
    if parts is None:
        return [{"mode": "unsupported", "reason": "unbalanced", "span": span(offset, offset + len(text))}]
    if len(parts) == 1 and not parts[0][0]:
        return []
    rows = []
    for body, start, end in parts:
        where = span(start, end)
        named = re.fullmatch(rf"\.({_IDENT})\s*(?:\((.*)\))?", body, re.S)
        if body == ".*":
            rows.append({"mode": "implicit_all", "span": where})
        elif named and named.group(2) is None:
            rows.append({"mode": "implicit_name", "name": named.group(1), "span": where})
        elif named:
            expr = named.group(2)
            lead = len(expr) - len(expr.lstrip())
            expr_start = start + body.index("(") + 1 + lead
            rows.append({"mode": "named", "name": named.group(1),
                         "expression": expr.strip() or None,
                         "expressionSpan": span(expr_start, expr_start + len(expr.strip())) if expr.strip() else None,
                         "span": where})
        elif not body:
            rows.append({"mode": "positional", "expression": None, "expressionSpan": None, "span": where})
        else:
            rows.append({"mode": "positional", "expression": body, "expressionSpan": where, "span": where})
    return rows


def normalize_connections(raw, ports=None, scope_signals=None):
    """Return per-port Connection records.

    ports: ordered [{"name","direction"}] of the resolved definition, or None
    when the definition is missing/blackbox (no port is invented then).
    scope_signals: names visible in the parent scope, used for .name/.* only.
    """
    modes = {row["mode"] for row in raw}
    out = {"connectionStyle": _style(modes), "connections": [], "diagnostics": []}
    if "unsupported" in modes:
        out["connections"] = []
        out["diagnostics"].append({"code": "unsupported_connection_list"})
        return out
    if ports is None:
        for row in raw:
            out["connections"].append(_row(row, row.get("name"), None, "unresolved", "definition_unresolved"))
        return out
    by_name = {p["name"]: p for p in ports}
    seen = set()
    positional = [r for r in raw if r["mode"] == "positional"]
    if len(positional) > len(ports):
        out["diagnostics"].append({"code": "too_many_positional", "extra": len(positional) - len(ports)})
    for index, row in enumerate(positional):
        if index >= len(ports):
            out["connections"].append(_row(row, None, None, "unresolved", "no_such_port"))
            continue
        port = ports[index]
        seen.add(port["name"])
        out["connections"].append(_positional(row, port))
    for row in raw:
        if row["mode"] in ("named", "implicit_name"):
            port = by_name.get(row["name"])
            if port is None:
                out["connections"].append(_row(row, row["name"], None, "unresolved", "no_such_port"))
            elif row["name"] in seen:
                out["connections"].append(_row(row, row["name"], port, "unresolved", "duplicate_port"))
            else:
                seen.add(row["name"])
                out["connections"].append(_named(row, port, scope_signals))
    if "implicit_all" in modes:
        for port in ports:
            if port["name"] in seen:
                continue
            seen.add(port["name"])
            if scope_signals is None:
                state, reason = "unresolved", "scope_unknown"
            elif port["name"] in scope_signals:
                state, reason = "connected", None
            else:
                state, reason = "unconnected", "no_matching_signal"
            row = next(r for r in raw if r["mode"] == "implicit_all")
            record = _row(row, port["name"], port, state, reason)
            if state == "connected":
                record["expression"] = port["name"]
            out["connections"].append(record)
    for port in ports:
        if port["name"] not in seen:
            out["connections"].append({"port": port["name"], "portKind": _kind(port), "mode": "omitted",
                                       "state": "unconnected", "reason": "omitted", "expression": None,
                                       "spans": {}})
    return out


def _style(modes):
    modes = modes - {"unsupported"} if modes != {"unsupported"} else modes
    if not modes:
        return "none"
    return next(iter(modes)) if len(modes) == 1 else "mixed"


def _kind(port):
    return PORT_KINDS.get(port.get("direction"), "unsupported")


def _row(row, name, port, state, reason):
    return {"port": name, "portKind": _kind(port) if port else None, "mode": row["mode"], "state": state,
            "reason": reason, "expression": row.get("expression"),
            "spans": {"connection": row["span"], **({"rhs": row["expressionSpan"]} if row.get("expressionSpan") else {})}}


def _named(row, port, scope_signals):
    if row["mode"] == "implicit_name":
        if scope_signals is None:
            return _row(row, port["name"], port, "unresolved", "scope_unknown")
        if port["name"] not in scope_signals:
            return _row(row, port["name"], port, "unresolved", "signal_not_found")
        record = _row(row, port["name"], port, "connected", None)
        record["expression"] = port["name"]
        return record
    return _finish(row, port)


def _positional(row, port):
    return _finish(row, port)


def _finish(row, port):
    if row.get("expression") is None:
        return _row(row, port["name"], port, "unconnected", "empty_connection")
    record = _row(row, port["name"], port, "connected", None)
    kind = _kind(port)
    if kind in ("inout", "interface", "unsupported"):
        record["state"] = "unsupported" if kind == "unsupported" else "connected"
        record["reason"] = {"unsupported": "ref_port", "inout": "bidirectional", "interface": "interface_port"}[kind]
    return record


def expression_ir(text, signal_widths=None, target_width=None, depth=0):
    """Convert an actual/RHS expression into IR nodes; unknown stays 'unknown'."""
    text = (text or "").strip()
    widths = signal_widths or {}
    if not text or depth > MAX_DEPTH:
        return {"kind": "unknown", "reason": "empty" if not text else "depth_limit", "text": text}
    node = _expr(text, widths, depth)
    node["text"] = text
    node = _extend(node, target_width)
    return node


def _expr(text, widths, depth):
    if _LITERAL.fullmatch(text):
        head = text.split("'")[0]
        return {"kind": "literal", "width": int(head) if head.isdigit() and "'" in text else None}
    sel = signal_range(text)
    if sel is not None:
        name, low, high = sel
        if low is None:
            return {"kind": "signal", "signal": name, "width": widths.get(name)}
        return {"kind": "bit_select" if low == high else "part_select", "signal": name,
                "low": low, "high": high, "width": high - low + 1}
    if re.fullmatch(rf"{_IDENT}\s*\[.*\]", text, re.S):
        return {"kind": "unknown", "reason": "dynamic_index", "baseSignal": re.match(_IDENT, text)[0]}
    repl = _REPL.fullmatch(text)
    if repl and re.fullmatch(r"\d+", repl.group(1)):
        inner = expression_ir(repl.group(2), widths, None, depth + 1)
        count = int(repl.group(1))
        width = inner.get("width")
        return {"kind": "replicate", "count": count, "operand": inner,
                "width": width * count if width is not None else None}
    if text.startswith("{") and text.endswith("}"):
        parts = _split_top(text[1:-1])
        if parts is None or not parts or len(parts) > MAX_PARTS:
            return {"kind": "unknown", "reason": "concat_unsupported"}
        items = [expression_ir(p[0], widths, None, depth + 1) for p in parts]
        widths_ = [i.get("width") for i in items]
        return {"kind": "concat", "parts": items,
                "width": sum(widths_) if all(w is not None for w in widths_) else None}
    cast = _CAST.fullmatch(text)
    if cast:
        inner = expression_ir(cast.group(2), widths, None, depth + 1)
        size = int(cast.group(1)) if cast.group(1).isdigit() else None
        return {"kind": "cast", "castType": cast.group(1), "operand": inner, "width": size,
                "widthKnown": size is not None}
    if re.fullmatch(rf"\$(?:signed|unsigned)\s*\(.*\)", text, re.S):
        inner = expression_ir(text[text.index("(") + 1:-1], widths, None, depth + 1)
        return {"kind": "cast", "castType": text[1:text.index("(")].strip(), "operand": inner,
                "width": inner.get("width"), "widthKnown": inner.get("width") is not None}
    if _CALL.match(text):
        return {"kind": "unknown", "reason": "function_call"}
    return {"kind": "unknown", "reason": "unsupported_expression"}


def _extend(node, target_width):
    width = node.get("width")
    if target_width is None or node["kind"] == "unknown":
        return node
    if width is None:
        node["conversion"] = {"kind": "unknown", "targetWidth": target_width}
    elif width == target_width:
        node["conversion"] = {"kind": "none"}
    elif width < target_width:
        node["conversion"] = {"kind": "extension", "from": width, "to": target_width,
                              "fill": "unknown_signedness"}
    else:
        node["conversion"] = {"kind": "truncation", "from": width, "to": target_width}
    return node


def classify_process(proc):
    """Normalize one process/assignment record, keeping each source span separate.

    proc: {"kind": continuous|blocking|nba|always_ff|always_comb|..., "lhs","rhs","guard",
    "clock","reset": {"text","span"} or None}
    """
    kind = PROCESS_KINDS.get(proc.get("kind"))
    out = {"statementKind": kind or "unknown", "spans": {}, "diagnostics": []}
    if kind is None:
        out["diagnostics"].append({"code": "unknown_process_kind"})
    if kind == "alias":
        out["certainty"] = "unknown"
        out["diagnostics"].append({"code": "alias_not_resolved"})
    chain = _guard_chain(proc.get("guard"))
    if chain:
        out["guards"] = chain
    if any(entry.get("unknown") for entry in chain):
        out["certainty"] = "unknown"
        out["diagnostics"].append({"code": "guard_not_evaluated"})
    for role in ("lhs", "rhs", "guard", "clock", "reset"):
        item = proc.get(role)
        if item and item.get("span"):
            out["spans"][role] = {"text": item.get("text"), **item["span"]}
            if item.get("negated"):
                out["spans"][role]["negated"] = True
    for role in ("lhs", "rhs"):
        item = proc.get(role)
        if item and item.get("text") and "span" in item:
            out[role] = expression_ir(item["text"])
    return out


def _guard_chain(guard):
    """Every enclosing guard, innermost first, with its own source span; unknown guards stay marked."""
    chain = []
    while guard:
        entry = {}
        if guard.get("unknown"):
            entry["unknown"] = True
        if guard.get("span"):
            entry.update(text=guard.get("text"), **guard["span"])
            if guard.get("negated"):
                entry["negated"] = True
        if guard.get("selector"):
            entry["selector"] = dict(text=guard["selector"].get("text"), **guard["selector"]["span"])
        chain.append(entry)
        guard = guard.get("outer")
    return chain


def classify_driver_load(processes):
    """Structural driver/load rows. Ordering between processes is never asserted.

    A process whose read set cannot be fully enumerated (unknown expression, unknown guard,
    missing RHS) is listed in unknownLoadProcesses; its reads are not guessed."""
    drivers, loads, unknown, aliased, unknown_loads = {}, {}, [], set(), []
    for proc in processes:
        info = classify_process(proc)
        if info["statementKind"] == "alias":
            aliased.update(_reads(info.get("lhs"))[0] + _reads(info.get("rhs"))[0])
            unknown.append(proc.get("id"))
            unknown_loads.append(proc.get("id"))
            continue
        if info.get("lhs", {}).get("kind", "unknown") == "unknown":
            unknown.append(proc.get("id"))
        lhs_names, complete = _reads(info.get("lhs"))
        for ref in lhs_names:
            drivers.setdefault(ref, []).append(proc.get("id"))
        reads = [proc.get("rhs")]
        if proc.get("compound"):
            reads.append(proc.get("lhs"))
        guard = proc.get("guard")
        while guard:
            if guard.get("selector"):
                reads.append(guard["selector"])
            reads.append(guard)
            guard = guard.get("outer")
        for item in reads:
            if not item or not item.get("text"):
                complete = False
                continue
            names, ok = _reads(expression_ir(item["text"]))
            complete = complete and ok
            for ref in names:
                loads.setdefault(ref, []).append(proc.get("id"))
        if not complete and proc.get("id") not in unknown_loads:
            unknown_loads.append(proc.get("id"))
    return {"drivers": drivers, "loads": loads, "unknownDriverProcesses": unknown,
            "unknownLoadProcesses": unknown_loads, "loadsComplete": not unknown_loads,
            "ordering": "unspecified", "timing": "not_modeled", "propagation": "structural_only",
            "multipleDrivers": sorted(s for s, p in drivers.items() if len(set(p)) > 1 and s not in aliased),
            "aliasedSignals": sorted(aliased)}


def _reads(node):
    """(signal names read by an expression IR node, whether every read was enumerated)."""
    if not node:
        return [], True
    if "signal" in node:
        return [node["signal"]], True
    if node.get("reason") == "dynamic_index":
        return [node["baseSignal"]], False
    if node["kind"] == "unknown":
        return [], False
    names, complete = [], True
    for child in [node.get("operand"), *node.get("parts", ())]:
        found, ok = _reads(child)
        names += found
        complete = complete and ok
    return names, complete


def _direction(row):
    if row.get("formKind") == "interface":
        return "interface"
    text = str(row.get("direction") or row.get("portKind") or "").lower()
    for key, name in (("inout", "inout"), ("ref", "ref"), ("out", "output"), ("in", "input")):
        if key in text:
            return name
    return "unknown"


def _piece_count(node):
    """Count expanded endpoints without materializing replicated expressions."""
    kind = node["kind"]
    if kind == "concat":
        return sum(_piece_count(part) for part in node["parts"])
    if kind == "replicate":
        return _piece_count(node["operand"]) * node["count"]
    if kind == "cast":
        return _piece_count(node["operand"])
    return 1


def _pieces(node, casts):
    """Source pieces of an expression IR node, most significant first."""
    kind = node["kind"]
    if kind == "signal":
        return [dict(ref=node["signal"], selection="whole", width=node.get("width"))]
    if kind in ("bit_select", "part_select"):
        return [dict(ref=node["signal"], selection="packed_slice", low=node["low"], high=node["high"],
                     width=node["width"])]
    if kind == "literal":
        return [dict(ref=None, selection="constant", width=node.get("width"))]
    if kind == "concat":
        return [p for part in node["parts"] for p in _pieces(part, casts)]
    if kind == "replicate":
        return _pieces(node["operand"], casts) * node["count"]
    if kind == "cast":
        operand = _pieces(node["operand"], casts)
        widths = [p["width"] for p in operand]
        casts.append(dict(kind="cast", castType=node["castType"], fromWidth=sum(widths) if None not in widths else None,
                          toWidth=node.get("width")))
        return operand
    if node.get("reason") == "dynamic_index":
        return [dict(ref=node["baseSignal"], selection="dynamic", width=None)]
    return [dict(ref=None, selection="unknown", width=None)]


def _declared_lsb(piece, ranges):
    """(LSB-based offset, declared back-conversion) of a piece; (None, None) when the declared range is missing."""
    if piece["selection"] == "whole":
        return 0, None
    if piece["selection"] != "packed_slice" or ranges.get(piece["ref"]) is None:
        return None, None
    try:
        rng = declared_range(*ranges[piece["ref"]])
        a, b = index_to_offset(rng, piece["low"]), index_to_offset(rng, piece["high"])
    except IRError:
        return None, None
    lsb = min(a, b)
    if abs(a - b) + 1 != piece["width"]:
        return None, None
    return lsb, {"left": offset_to_index(rng, lsb + piece["width"] - 1), "right": offset_to_index(rng, lsb)}


def _dynamic_candidate(ref, widths):
    width = (widths or {}).get(ref)
    if type(width) is int and width > 0:
        return {"certainty": "conservative", "low": 0, "high": width - 1}
    return {"certainty": "unknown"}


def connection_ir(row, signal_ranges=None, signal_widths=None):
    """Convert one frontend connection row (actualText/actualSpan/formalWidth/direction) into the 89 8.3/8.4
    Connection shape. Anything not evidenced stays None/unknown; nothing is inferred from RTL conventions.
    Endpoint ids are local to this Connection. signal_ranges: {name: (left, right)} declared packed ranges;
    a slice without its declared range leaves bitMapping None."""
    port = row.get("port")
    direction = _direction(row)
    target = dict(endpointId="target", portOrSignalRef=port, selection="whole")
    out = dict(port=port, direction=direction, state=row.get("state"), connectionStyle=row.get("style"), sourceEndpoints=[],
               targetEndpoints=[target], bitMapping=None, conversion=[], sourceSpans={},
               certainty="unknown", reason=None)
    if row.get("actualSpan"):
        out["sourceSpans"]["actual"] = dict(row["actualSpan"], text=row.get("actualText"))
    if direction in ("inout", "ref", "interface", "unknown"):
        out["reason"] = {"inout": "bidirectional_not_single_driver", "ref": "ref_unsupported",
                         "interface": "interface_unsupported", "unknown": "direction_unknown"}[direction]
        return out
    if row.get("state") != "connected" or not row.get("actualText"):
        out["reason"] = "not_connected" if row.get("state") == "unconnected" else "connection_unresolved"
        return out
    formal = row.get("formalWidth")
    is_output = direction == "output"
    node = expression_ir(row["actualText"], signal_widths, None if is_output else formal)
    if _piece_count(node) > MAX_PARTS:
        out["reason"] = "endpoint_expansion_limit"
        return out
    if node["kind"] == "signal" and node.get("width") is None and isinstance(row.get("actualWidth"), int):
        node["width"] = row["actualWidth"]
        node = _extend(node, None if is_output else formal)
    casts = []
    pieces = _pieces(node, casts)
    unsupported = {n for n, s in (row.get("signals") or {}).items() if s.get("shape") == "unsupported"}
    for piece in pieces:
        if piece["ref"] in unsupported and piece["selection"] == "packed_slice":
            piece["width"] = None
    ranges = signal_ranges or {}
    segments, offset, known = [], 0, True
    for number, piece in enumerate(pieces):
        piece["endpointId"] = "source%d" % number
        if piece["width"] is None:
            known = False
    for piece in reversed(pieces):
        if piece["width"] is None:
            break
        if piece["selection"] != "constant":
            lsb, declared = _declared_lsb(piece, ranges)
            segment = dict(sourceEndpointId=piece["endpointId"], targetEndpointId="target",
                           sourceLsbOffset=lsb, targetLsbOffset=offset, length=piece["width"], order="forward")
            if declared is not None:
                segment["sourceDeclaredRange"] = declared
            segments.append(segment)
        offset += piece["width"]
    for piece in pieces:
        if piece["selection"] != "constant":
            end = dict(endpointId=piece["endpointId"], portOrSignalRef=piece["ref"], selection=piece["selection"])
            if piece["selection"] == "packed_slice":
                end.update(low=piece["low"], high=piece["high"])
            if piece["selection"] == "dynamic":
                end.update(_dynamic_candidate(piece["ref"], signal_widths))
            out["sourceEndpoints"].append(end)
    conversion = list(casts)
    shape = node.get("conversion") or {}
    if shape.get("kind") == "extension":
        frontend = row.get("conversion")
        conversion.append(dict(kind=frontend if frontend in ("sign_extend", "zero_extend") else "extension",
                               fromWidth=shape["from"], toWidth=shape["to"]))
    elif shape.get("kind") == "truncation":
        conversion.append(dict(kind="truncate", fromWidth=shape["from"], toWidth=shape["to"]))
    elif shape.get("kind") == "unknown":
        conversion.append(dict(kind="unknown", fromWidth=None, toWidth=shape["targetWidth"]))
    out["conversion"] = conversion
    if known and node["kind"] != "unknown":
        offset_unknown = any(s["sourceLsbOffset"] is None for s in segments)
        out["bitMapping"] = None if offset_unknown else segments
        if offset_unknown:
            out["reason"] = "declared_range_unknown"
        unresolved = offset_unknown or any(c["kind"] == "unknown" for c in conversion)
        out["certainty"] = "unknown" if unresolved else "exact"
    else:
        dynamic = [p for p in pieces if p["selection"] == "dynamic"]
        out["reason"] = "dynamic_select" if dynamic else "width_unknown"
        candidates_known = all(_dynamic_candidate(p["ref"], signal_widths)["certainty"] == "conservative"
                               for p in dynamic)
        out["certainty"] = "conservative" if dynamic and candidates_known else "unknown"
    if is_output:
        # The formal drives the actual lvalue. Reverse the endpoint orientation
        # and clip mappings to the formal width before reporting them.
        actuals = out["sourceEndpoints"]
        out["sourceEndpoints"] = [dict(endpointId="port", portOrSignalRef=port, selection="whole")]
        out["targetEndpoints"] = actuals
        if out["bitMapping"] is not None:
            mapped = []
            for segment in out["bitMapping"]:
                start = segment["targetLsbOffset"]
                length = min(segment["length"], max(0, formal - start)) if type(formal) is int else 0
                if length:
                    item = dict(sourceEndpointId="port", targetEndpointId=segment["sourceEndpointId"],
                                sourceLsbOffset=start, targetLsbOffset=segment["sourceLsbOffset"],
                                length=length, order=segment["order"])
                    if "sourceDeclaredRange" in segment and length == segment["length"]:
                        item["targetDeclaredRange"] = segment["sourceDeclaredRange"]
                    mapped.append(item)
            out["bitMapping"] = mapped if type(formal) is int else None
        actual = row.get("actualWidth")
        if type(formal) is int and type(actual) is int and formal != actual:
            kind = "truncate" if formal > actual else row.get("conversion")
            if kind not in ("truncate", "sign_extend", "zero_extend"):
                kind = "unknown"
            out["conversion"] = [dict(kind=kind, fromWidth=formal, toWidth=actual)]
            if kind == "unknown":
                out["certainty"] = "unknown"
        if any(p["selection"] == "constant" for p in pieces) or type(formal) is not int:
            out["certainty"] = "unknown"
    return out


def extract_processes(text):
    """Assignment records of one SystemVerilog text, with every instance walked (offsets index into `text`)."""
    import pyslang as slang
    manager = slang.SourceManager()
    bag = slang.Bag()
    tree = slang.syntax.SyntaxTree.fromBuffers([manager.assignText("src", text)], manager, bag)
    compilation = slang.ast.Compilation(bag)
    compilation.addSyntaxTree(tree)
    bodies = [top.body for top in compilation.getRoot().topInstances]
    return process_records(slang, bodies, lambda _buffer: text, lambda _position: {}, descend=True)


def process_records(slang, bodies, text_of, locate, descend=False):
    """Assignment records with separate LHS/RHS/guard/clock/reset source spans for the given scope bodies.

    text_of(buffer_id) gives the source text; locate(position) adds artifact/line to each span. Child
    instances are walked only when descend is set, so an instance row keeps just its own processes.
    Clock/reset are set only when the sensitivity list and the outermost `if` condition give evidence:
    a reset is an event signal that is the outermost condition (optionally negated); a clock is the
    single remaining event. Otherwise the role is left out (unknown)."""
    records = []
    alias = getattr(slang.ast, "NetAliasSymbol", None)
    primitive = getattr(slang.ast, "PrimitiveInstanceSymbol", None)

    def item(node):
        rng = node.sourceRange
        text = text_of(rng.start.buffer)
        return dict(text=text[rng.start.offset:rng.end.offset],
                    span=dict(start=rng.start.offset, end=rng.end.offset, **locate(rng.start)))

    def assign_record(node, kind, guard, clock, reset):
        compound = getattr(node, "op", None) is not None
        rhs = item(node.right.right if compound else node.right)
        return dict(id="p%d" % len(records), kind=kind, lhs=item(node.left), rhs=rhs,
                    guard=guard, clock=clock, reset=reset, **({"compound": True} if compound else {}))

    def unknown_record(guard=None, clock=None, reset=None):
        return dict(id="p%d" % len(records), kind="unknown_statement", lhs=None, rhs=None,
                    guard=guard, clock=clock, reset=reset)

    def walk(stmt, guard, clock, reset, top):
        name = type(stmt).__name__
        if name == "ConditionalStatement":
            cond = item(stmt.conditions[0].expr)
            if top and reset is None:
                found_reset, found_clock = _reset_clock(cond, top)
                if found_reset is not None:
                    reset, clock = found_reset, found_clock
            nested = dict(outer=guard) if guard else {}
            walk(stmt.ifTrue, dict(cond, **nested), clock, reset, None)
            if stmt.ifFalse is not None:
                walk(stmt.ifFalse, dict(cond, negated=True, **nested), clock, reset, None)
            return
        if name == "BlockStatement":
            walk(stmt.body, guard, clock, reset, top)
            return
        if name == "StatementList":
            for index, sub in enumerate(stmt.list):
                walk(sub, guard, clock, reset, top if index == 0 else None)
            return
        if name == "ExpressionStatement" and type(stmt.expr).__name__ != "AssignmentExpression":
            records.append(unknown_record(guard, clock, reset))
            return
        if name != "ExpressionStatement":
            selector = {"selector": item(stmt.expr)} if name == "CaseStatement" else {}
            guard = dict(unknown=True, **selector, **({"outer": guard} if guard else {}))
        found = []

        def visitor(node):
            if isinstance(node, slang.ast.AssignmentExpression):
                found.append(node)
        stmt.visit(visitor)
        for node in found:
            records.append(assign_record(node, "nba" if node.isNonBlocking else "blocking", guard, clock, reset))

    def collect(scope):
        for child in scope:
            if isinstance(child, slang.ast.ContinuousAssignSymbol):
                if isinstance(child.assignment, slang.ast.AssignmentExpression):
                    records.append(assign_record(child.assignment, "continuous", None, None, None))
                else:
                    records.append(unknown_record())
            elif isinstance(child, slang.ast.ProceduralBlockSymbol):
                stmt, events = child.body, []
                if type(stmt).__name__ == "TimedStatement":
                    timing = stmt.timing
                    raw = [e for e in (getattr(timing, "events", None) or [timing]) if hasattr(e, "expr")]
                    if raw and all(str(e.edge) in EDGE_KINDS for e in raw):
                        events = [item(e.expr) for e in raw]
                    stmt = stmt.stmt
                walk(stmt, None, events[0] if len(events) == 1 else None, None, events or None)
            elif isinstance(child, slang.ast.InstanceSymbol):
                if descend:
                    collect(child.body)
            elif isinstance(child, (slang.ast.GenerateBlockSymbol,)) and not child.isUninstantiated:
                collect(child)
            elif isinstance(child, slang.ast.GenerateBlockArraySymbol):
                for entry in child.entries:
                    collect(entry)
            elif alias is not None and isinstance(child, alias):
                records.append(dict(id="p%d" % len(records), kind="alias"))
            elif primitive is not None and isinstance(child, primitive):
                records.append(unknown_record())

    for body in bodies:
        collect(body)
    return records


def _reset_clock(cond, events):
    name = re.sub(r"^\s*[!~]\s*", "", cond["text"]).strip()
    resets = [e for e in events if e["text"] == name]
    others = [e for e in events if e["text"] != name]
    if len(resets) == 1 and len(others) == 1:
        return resets[0], others[0]
    return None, None


IMPACT_STAGES = ["changed_file", "include_dependency", "definition", "instance", "connection_type_dependency", "trace_candidate"]


def reresolution_candidates(stored, current_items):
    """Stored instances absent from the current elaboration get candidates only; nothing is replaced or anchored here.
    Candidates are current instances of the same module; no ranking or best match is chosen (the spec gives no rule)."""
    old = [r for r in (stored or {}).get("items") or [] if isinstance(r, dict) and isinstance(r.get("path"), str)]
    now = [r for r in current_items or [] if isinstance(r, dict) and isinstance(r.get("path"), str)]
    present = {elaboration.identity(r) for r in now}
    by_module, by_definition = {}, {}
    for row in now:
        if isinstance(row.get("module"), str):
            by_module.setdefault(row["module"], []).append(row)
        if isinstance(row.get("definitionRef"), str):
            by_definition.setdefault(row["definitionRef"], []).append(row)
    rows = []
    for row in old:
        if elaboration.identity(row) in present:
            continue
        module = row.get("module")
        definition = row.get("definitionRef")
        matches = (by_definition.get(definition, []) if isinstance(definition, str)
                   else by_module.get(module, []) if isinstance(module, str) else [])
        matches = sorted(matches, key=lambda r: repr(elaboration.identity(r)))
        same = [r["path"] for r in matches]
        rows.append(dict(oldPath=row["path"], oldPathSegments=row.get("pathSegments"), oldArtifactId=row.get("artifactId"),
                         oldDefinitionRef=definition, candidateSegments=[r.get("pathSegments") for r in matches],
                         status="candidates" if same else "unresolved", candidates=same, autoReplaced=False))
    return rows


def change_impact(stored, data, current_items=None, traces=None):
    """elaboration.impact plus the §8.5 stage order. `traces` maps instance path -> trace ids already known to the caller;
    without it the trace stage is 'unknown', not empty. A full re-analysis is always a valid substitute for this narrowing."""
    base = elaboration.impact(stored, data)
    affected = base.get("affectedPaths", [])
    lower = base.get("lowerBound") is True
    unknown = list(base.get("unaffectedPaths", [])) if lower else []
    if traces is None:
        trace = dict(status="unknown", candidates=[], unconfirmed=[])
    else:
        ids = sorted({t for p in affected for t in traces.get(p, [])})
        unconfirmed = sorted({t for p in unknown for t in traces.get(p, [])})
        trace = dict(status="partial" if unknown else "known", candidates=ids, unconfirmed=unconfirmed)
    return dict(base, stages=list(IMPACT_STAGES), stageResults=_stage_results(stored, data, base, trace),
                traceCandidates=trace,
                unknownPaths=unknown,
                unknownReason="package, macro and typedef dependencies are not traced" if lower else None,
                reresolution=[] if current_items is None else reresolution_candidates(stored, current_items),
                incremental="optional")


def _include_closure(stored, data, files):
    """Files reached from `files` by walking recorded include edges (included -> includers), plus the files themselves."""
    maps = [m for m in ((stored or {}).get("includeEdges"), (data or {}).get("includeEdges")) if isinstance(m, dict)]
    return elaboration.include_ancestors(elaboration.include_reverse(*maps), files)


def _stage_results(stored, data, base, trace):
    """Per-stage invalidation in IMPACT_STAGES order; each stage is derived only from the earlier ones.
    Type and dependency (package/macro/typedef) changes are not traced, so every instance is listed for them."""
    if base.get("scope") == "none":
        return [dict(stage=s, state="none", items=[]) for s in IMPACT_STAGES]
    items = [r for r in (stored or {}).get("items") or [] if isinstance(r, dict) and isinstance(r.get("path"), str)]
    everything = base.get("scope") == "all"
    files = list(base.get("changedFiles") or [])
    state = "all" if everything else "narrowed"
    reached = sorted(_include_closure(stored, data, files) - set(files)) if not everything else []
    affected = set(base.get("affectedPaths") or [])
    definitions = sorted({r["module"] for r in items if r["path"] in affected and isinstance(r.get("module"), str)})
    every = sorted(r["path"] for r in items)
    connections = sorted(affected) if everything else list(base.get("connectionPaths") or [])
    return [
        dict(stage="changed_file", state="known" if files else "unknown", items=files),
        dict(stage="include_dependency", state="unknown" if everything else "known", items=reached),
        dict(stage="definition", state=state, items=definitions),
        dict(stage="instance", state=state, items=sorted(affected)),
        dict(stage="connection_type_dependency", state="partial",
             items=dict(connections=connections, types=every, dependencies=every, conservative=["types", "dependencies"])),
        dict(stage="trace_candidate", state=trace["status"], items=list(trace["candidates"]),
             unconfirmed=list(trace["unconfirmed"])),
    ]
