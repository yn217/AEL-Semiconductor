"""Instance identity and parameter bindings for elaborated designs (docs/92 8.3).

Input is the frontend's elaboration result; nothing here ranks parameter sources
or infers values the frontend did not report.
"""
import hashlib
import json

PATH_KINDS = ("instance", "generate", "array_index")
PARAM_SOURCES = ("default", "instance_override", "profile_override", "derived")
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
    if source not in PARAM_SOURCES:
        source = None
        problems.append("source")
    if resolution not in RESOLUTIONS:
        resolution = "unknown"
        problems.append("resolution")
    if source is None and resolution == "resolved":
        resolution = "unknown"
    binding = {
        "parameterRef": ref,
        "source": source,
        "typeRef": raw.get("typeRef"),
        "expressionSpan": raw.get("expressionSpan"),
        "resolution": resolution,
    }
    if resolution == "resolved" and "value" in raw:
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
        if "width" in raw:
            w = raw["width"]
            if isinstance(w, dict) and "resolved" in w and isinstance(w.get("expression"), str):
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
