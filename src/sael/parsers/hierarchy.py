"""Bounded structural hierarchy queries over registered RTL sources."""
from collections import defaultdict, OrderedDict
import re
from threading import Lock

from sv_adapter import module_units, parse_module

_lock = Lock()
_SIGNAL = re.compile(r"([A-Za-z_][A-Za-z0-9_$]{0,255})\s*(?:\[\s*(-?\d{1,9})\s*(?:(:|\+:|-:)\s*(-?\d{1,9})\s*)?\])?")


def signal_range(expression):
    """Return the local signal name and inclusive indices for a constant select."""
    match = _SIGNAL.fullmatch(expression.strip()) if isinstance(expression, str) and len(expression) <= 320 else None
    if not match:
        return None
    name, first, op, second = match.groups()
    if first is None:
        return name, None, None
    first = int(first)
    if op is None:
        return name, first, first
    second = int(second)
    if op in {"+:", "-:"}:
        if second <= 0:
            return None
        second = first + second - 1 if op == "+:" else first - second + 1
    return name, min(first, second), max(first, second)


_LITERAL = re.compile(r"(?:\d+)?'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|\d+|'[01xXzZ]")


def signal_parts(expression):
    """Flatten a bounded concatenation into local signal selections.

    Literal components contribute no signal. Other expressions are unsupported.
    No packed output positions are inferred.
    """
    if not isinstance(expression, str) or len(expression) > 2048:
        return None
    parts = []

    def visit(text, depth):
        text = text.strip()
        if depth > 8 or len(parts) >= 64:
            return False
        selected = signal_range(text)
        if selected is not None:
            parts.append((selected, text))
            return True
        if _LITERAL.fullmatch(text):
            return True
        if not (text.startswith("{") and text.endswith("}")):
            return False
        inner, level, start = text[1:-1], 0, 0
        for i, char in enumerate(inner):
            if char in "{[":
                level += 1
            elif char in "}]":
                level -= 1
                if level < 0:
                    return False
            elif char == "," and level == 0:
                if not visit(inner[start:i], depth + 1):
                    return False
                start = i + 1
        return level == 0 and visit(inner[start:], depth + 1)

    return parts if visit(expression, 0) and parts else None


def overlap(left, right):
    if left[0] != right[0]:
        return None
    if left[1] is None or right[1] is None:
        return "same_signal" if left[1] is None and right[1] is None else "width_unknown"
    return "overlap" if max(left[1], right[1]) <= min(left[2], right[2]) else None


def instance_domains(page, clock_ports, reset_ports=()):
    """Original clock/reset expressions per instance from a children() page, for caller-declared port names only.
    Which ports are clocks/resets is never guessed; clocks and resets stay separate; nothing says whether a crossing is safe."""
    rows = []
    if not isinstance(page, dict) or page.get("status") != "available":
        return rows
    for edge in page.get("items", ()):
        if edge.get("connectionMode") != "named":
            rows.append(dict(instance=edge.get("instance"), clocks=[], resets=[], status="connections_unsupported"))
            continue
        pick = lambda ports: [dict(port=c["name"], expression=c.get("expression")) for c in edge["connections"]
                              if c["name"] in ports]
        rows.append(dict(instance=edge["instance"], module=edge["module"], status="ok",
                         anchorRef=f"{page['artifactId']}#{page['module']}/{edge['instance']}",
                         clocks=pick(set(clock_ports)), resets=pick(set(reset_ports))))
    return rows


def module_interface(model, module):
    """Ports and integer parameter defaults of one unambiguous module, read from the model's RTL.
    Types are source text; clock/reset domains are not inferred from RTL."""
    page = children(model, module, 0, 1)
    if page["status"] != "available":
        return {"module": module, "status": page["status"], "ports": [], "parameters": []}
    artifact = page["artifactId"]
    index = model.sv_module_indexes.get_or_build((artifact, module), lambda: None)
    ports, error = index.module_ports(module)
    parameters, perror = index.module_parameters(module)
    types, terror = index.module_parameter_types(module)
    if error or perror or terror:
        return {"module": module, "status": "unsupported", "reason": error or perror or terror,
                "artifactId": artifact, "ports": [], "parameters": []}
    names = list(parameters) + [n for n in types if n not in parameters]
    return {"module": module, "status": "available", "artifactId": artifact,
            "ports": [{"name": n, "direction": p["direction"], "width": p["width"], "type": p["type"]}
                      for n, p in ports.items()],
            "parameters": [{"name": n, "default": parameters.get(n), "type": types.get(n)} for n in names]}


def children(model, module, start=0, size=50, signal=None):
    if not 0 <= start <= 1_000_000 or not 1 <= size <= 100:
        raise ValueError("invalid hierarchy page")
    # Cache by immutable snapshot model. Module scans and parses are shared
    # across concurrent requests for the same snapshot.
    with _lock:
        names = getattr(model, "hierarchy_names", None)
        if names is None:
            names = defaultdict(list)
            units = {}
            paths = {r.get("path"): key for key, r in model.records.items()
                     if r.get("kind") == "Artifact" and r.get("artifactKind") == "rtl"
                     and model.profile in r.get("profiles", [])}
            for path in model.profiles[model.profile].get("orderedSources", []):
                key = paths.get(path.replace("\\", "/"))
                if key not in model.sources:
                    continue
                source = model.sources[key]
                found = units.get(key)
                if found is None:
                    found = units[key] = module_units(source)
                for name, ranges in found.items():
                    names[name].extend([key] * len(ranges))
            model.hierarchy_names = names
            model.hierarchy_units = units
        candidates = names.get(module, ())
        if len(candidates) != 1:
            return {"module": module, "status": "ambiguous" if candidates else "missing",
                    "artifactId": None, "items": [], "total": 0}
        artifact = candidates[0]
        source = model.sources[artifact]
        with source.path.open("rb") as stream:
            source.check(stream)
        key = (artifact, module)
        index = model.sv_module_indexes.get_or_build(key, lambda: parse_module(
            source, module, unit_ranges=model.hierarchy_units[artifact][module]))
        if index.parseLevel != "L1-selective":
            return {"module": module, "status": "unsupported", "artifactId": artifact,
                    "items": [], "total": 0}
        instances = index.instances.get(module, ())
        if signal is not None:
            selected = signal_parts(signal)
            if not selected:
                raise ValueError("invalid signal name")
            nets = getattr(model, "hierarchy_nets", None)
            if nets is None:
                nets = model.hierarchy_nets = OrderedDict()
            if key not in nets:
                bindings = defaultdict(list)
                for edge in instances:
                    if edge["connectionMode"] != "named":
                        continue
                    for port in edge["connections"]:
                        expression = port.get("expression")
                        for part_index, (parsed, part) in enumerate(signal_parts(expression) or ()):
                            bindings[parsed[0]].append((parsed, {"instance": edge["instance"],
                                "module": edge["module"], "port": port["name"], "expression": expression,
                                "segment": part, "segmentIndex": part_index}))
                nets[key] = bindings
            nets.move_to_end(key)
            while len(nets) > 8:
                nets.popitem(last=False)
            pages = getattr(model, "hierarchy_net_results", None)
            if pages is None:
                pages = model.hierarchy_net_results = OrderedDict()
            query = (key, tuple(part for part, _ in selected))
            endpoints = pages.get(query)
            if endpoints is None:
                selections = defaultdict(list)
                for selection, _ in selected:
                    selections[selection[0]].append(selection)
                endpoints = []
                for name, ranges in selections.items():
                    for parsed, port in nets[key].get(name, ()):
                        matches = [overlap(selection, parsed) for selection in ranges]
                        match = next((m for m in matches if m and m != "width_unknown"),
                                     "width_unknown" if "width_unknown" in matches else None)
                        if match:
                            endpoints.append((port, match))
                if len(endpoints) <= 100_000:
                    pages[query] = endpoints
                    while len(pages) > 16 or sum(map(len, pages.values())) > 100_000:
                        pages.popitem(last=False)
            else:
                pages.move_to_end(query)
            return {"module": module, "status": "available", "artifactId": artifact,
                    "signal": signal, "items": [{**port, "match": match}
                        for port, match in endpoints[start:start + size]],
                    "total": len(endpoints), "start": start}
        items = []
        for edge in instances[start:start + size]:
            targets = names.get(edge["module"], ())
            items.append({**edge, "connections": edge["connections"][:100],
                          "connectionCount": len(edge["connections"]),
                          "parameterOverrides": edge["parameterOverrides"][:100],
                          "artifactId": targets[0] if len(targets) == 1 else None,
                          "resolution": "resolved" if len(targets) == 1 else
                          "ambiguous" if targets else "missing"})
        declaration = next((node for node in index.nodes
                            if node["locator"]["nodeKind"] == "ModuleDeclaration"), None)
        return {"module": module, "status": "available", "artifactId": artifact,
                "startLine": declaration["span"]["startLine"] if declaration else 1,
                "items": items, "total": len(instances), "start": start}
