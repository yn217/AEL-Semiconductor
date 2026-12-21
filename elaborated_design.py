"""Connection and dependency normalization for elaborated designs (docs/92 8.4).

Pure text-level rules over already-extracted instance and process data. Anything
the rules cannot decide is returned as "unknown"/"unsupported", never guessed.
"""
import re

from hierarchy import signal_range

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
                 "nba": "nonblocking_assign"}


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
        return {"kind": "unknown", "reason": "dynamic_index"}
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
    for role in ("lhs", "rhs", "guard", "clock", "reset"):
        item = proc.get(role)
        if item and item.get("span"):
            out["spans"][role] = {"text": item.get("text"), **item["span"]}
    for role in ("lhs", "rhs"):
        item = proc.get(role)
        if item and item.get("text") and "span" in item:
            out[role] = expression_ir(item["text"])
    return out


def classify_driver_load(processes):
    """Structural driver/load rows. Ordering between processes is never asserted."""
    drivers, loads, unknown = {}, {}, []
    for proc in processes:
        info = classify_process(proc)
        if info.get("lhs", {}).get("kind", "unknown") == "unknown":
            unknown.append(proc.get("id"))
        for ref in _signals(info.get("lhs")):
            drivers.setdefault(ref, []).append(proc.get("id"))
        for role in ("rhs", "guard"):
            expr = proc.get(role)
            if expr and expr.get("text"):
                for ref in _signals(expression_ir(expr["text"])):
                    loads.setdefault(ref, []).append(proc.get("id"))
    return {"drivers": drivers, "loads": loads, "unknownDriverProcesses": unknown, "ordering": "unspecified",
            "timing": "not_modeled", "propagation": "structural_only",
            "multipleDrivers": sorted(s for s, p in drivers.items() if len(set(p)) > 1)}


def _signals(node):
    if not node:
        return []
    if "signal" in node:
        return [node["signal"]]
    found = []
    for key in ("operand",):
        found += _signals(node.get(key))
    for part in node.get("parts", ()):
        found += _signals(part)
    return found
