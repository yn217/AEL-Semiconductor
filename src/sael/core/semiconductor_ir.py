"""Candidate semiconductor IR: layers/ownership IRStore (docs/89 8.1), common record checks (8.2), node-type contract (8.3),
connection/dependency helpers (8.4) and the check, index and update pipeline (8.5).

Pure data checks. Nothing here parses RTL, evaluates expressions or approves records.
The 8.5 pipeline never invents rules the spec does not state: unresolved facts stay unknown/unresolved and are reported.
Separate from the MVP schema v1.
"""
import copy
import threading
import tempfile
from hashlib import sha256
from types import MappingProxyType
import json
import os
import re
from pathlib import Path

from jsonschema import Draft202012Validator


LAYERS = ("intent", "syntax", "elaborated", "evidence")
QUALITIES = ("complete", "partial", "unsupported", "unresolved")
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]*\Z")
WIDTH_PATTERN = re.compile(r"[1-9][0-9]*\Z")
TYPE_KINDS = ("Bool", "Int", "UInt", "Bits", "Enum", "Quantity", "Ref", "Array", "Record", "Text", "Unknown")
COMMON = ("id", "kind", "layer", "snapshotId", "profileId", "origin", "quality", "diagnosticRefs")

ENUMS = {
    "unitKind": ("module", "interface", "package", "unknown"),
    "direction": ("input", "output", "inout", "ref", "unsupported"),
    "storageKind": ("net", "variable", "parameter"),
    "widthState": ("known", "unknown", "unsupported"),
    "signedness": ("signed", "unsigned", "unknown"),
    "logicStates": ("2-state", "4-state", "unknown"),
    "selectionKind": ("whole", "packed_slice", "unpacked_index", "dynamic"),
    "processKind": ("comb", "ff", "latch", "continuous", "unknown"),
    "updatePhase": ("blocking", "nba", "continuous", "unknown"),
    "domainKind": ("clock", "reset", "unknown"),
    "edge": ("posedge", "negedge", "none", "unknown"),
    "resourceKind": ("bank", "entry", "VC", "queue", "other"),
    "dependencyKind": ("data", "control", "connect", "clock", "reset"),
    "certainty": ("definite", "conservative", "unknown"),
    "conversion": ("none", "sign_extend", "zero_extend", "truncate", "cast"),
    "order": ("forward", "reverse"),
    "indexDirection": ("ascending", "descending"),
}

# reference field -> node kinds it may point to (only where the docs/89 8.3 field name determines the target)
TARGET_KINDS = {"typeRef": ("Type",), "definitionRef": ("DesignUnit",), "parentRef": ("Instance",),
                "instanceRef": ("Instance",), "portOrSignalRef": ("Port", "Signal"), "signalRef": ("Port", "Signal"),
                "processRef": ("Process",), "portRefs": ("Port",), "domainRefs": ("Domain",),
                "assignmentRefs": ("Assignment",), "parameterRefs": ("Signal",), "connectionRef": ("Connection",),
                "sourceEndpoints": ("Endpoint",), "targetEndpoints": ("Endpoint",)}
TARGET_KINDS.update({"fieldTypeRef": ("Type",), "sourceEndpointId": ("Endpoint",),
                     "targetEndpointId": ("Endpoint",)})
OWNER_KINDS = {"Port": ("DesignUnit",), "Signal": ("DesignUnit",), "Process": ("DesignUnit",)}

# kind -> (required fields, fields that hold references to other nodes)
SPECS = {
    "DesignUnit": (("name", "unitKind", "declarationRefs", "parameterRefs", "portRefs"),
                   ("declarationRefs", "portRefs", "parameterRefs")),
    "Instance": (("pathSegments", "parentRef", "parameterBindings"), ("parentRef", "definitionRef")),
    "Port": (("ownerRef", "name", "direction", "typeRef", "domainRefs"), ("ownerRef", "typeRef", "domainRefs")),
    "Signal": (("ownerRef", "name", "typeRef", "storageKind"), ("ownerRef", "typeRef")),
    "Type": (("typeKind", "widthState", "signedness", "logicStates", "dimensions", "unit", "domain"), ()),
    "Endpoint": (("instanceRef", "portOrSignalRef", "selection"), ("instanceRef", "portOrSignalRef")),
    "Connection": (("sourceEndpoints", "targetEndpoints", "bitMapping", "conversion", "sourceSpans"),
                   ("sourceEndpoints", "targetEndpoints")),
    "Conversion": (("connectionRef", "conversion", "sourceEndpointId", "targetEndpointId", "sourceWidth",
                    "targetWidth", "widthState"), ("connectionRef",)),
    "Process":(("ownerRef", "processKind", "eventRefs", "assignmentRefs"), ("ownerRef", "assignmentRefs")),
    "Assignment": (("targetRef", "exprRef", "guardRefs", "updatePhase", "processRef"), ("targetRef", "processRef")),
    "Domain": (("domainKind", "signalRef", "edge", "relationRefs"), ("signalRef", "relationRefs")),
    "Operation": (("phaseRefs", "resourceRefs", "guardRefs", "effectRefs"), ("resourceRefs",)),
    "Resource": (("ownerRef", "resourceKind", "identityKeys"), ("ownerRef",)),
    "Dependency": (("fromRef", "toRef", "kind", "certainty", "guardRefs"), ("fromRef", "toRef")),
}
OPTIONAL = {
    "Instance": ("definitionRef", "unresolvedReason"),
    "Type": ("width", "widthReason", "refKind", "fields"),
    "Port": ("unsupportedReason",),
}
QUANTITY_UNITS = ("bit", "byte", "Hz", "s", "cycle", "W", "J", "mm2")
PREFIXABLE_UNITS = ("bit", "byte", "Hz", "s", "W", "J")
UNIT_PREFIXES = ("k", "M", "G", "m", "u", "n", "p")
# Dependency uses "kind" for the node kind; its dependency kind is carried in "dependencyKind".
SPECS["Dependency"] = (("fromRef", "toRef", "dependencyKind", "certainty", "guardRefs"), ("fromRef", "toRef"))


DIGEST_PATTERN = re.compile(r"(?:[a-f0-9]{64}|sha256:[a-f0-9]+)\Z")
SPAN_KEYS = ("artifactId", "start", "end")


def _is_id(value):
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def _is_int(value):
    return type(value) is int


def _one_of(value, allowed):
    return isinstance(value, str) and value in allowed


def _nonempty(value):
    return isinstance(value, str) and value.strip() != ""


def _id_list(value):
    return isinstance(value, list) and all(_is_id(v) for v in value)


def _type_errors(node, err):
    if node["typeKind"] not in TYPE_KINDS:
        err("typeKind", "unknown typeKind %r" % (node["typeKind"],))
    for field in ("unit", "domain"):
        if node.get(field) is not None and not _nonempty(node[field]):
            err(field, "must be null (unknown) or a non-empty string")
    for field in ("widthState", "signedness", "logicStates"):
        if node[field] not in ENUMS[field]:
            err(field, "must be one of %s" % ", ".join(ENUMS[field]))
    dims = node["dimensions"]
    packed_width = None
    if not isinstance(dims, dict) or set(dims) != {"packed", "unpacked"} \
            or not isinstance(dims["packed"], list) or not isinstance(dims["unpacked"], list):
        err("dimensions", "must be an object with packed and unpacked lists")
    else:
        packed_width = 1
        for i, d in enumerate(dims["packed"]):
            if not isinstance(d, dict) or set(d) != {"left", "right"} or not _is_int(d["left"]) or not _is_int(d["right"]):
                err("dimensions.packed[%d]" % i, "needs integer left and right only")
                packed_width = None
            elif packed_width is not None:
                packed_width *= abs(d["left"] - d["right"]) + 1
        for i, d in enumerate(dims["unpacked"]):
            if not isinstance(d, dict) or set(d) != {"count", "direction"} or not _is_int(d["count"]) \
                    or d["count"] < 1 or d["direction"] not in ENUMS["indexDirection"]:
                err("dimensions.unpacked[%d]" % i, "needs positive integer count and direction ascending/descending")
        if not dims["packed"]:
            packed_width = None
    state, width = node["widthState"], node.get("width")
    if state == "known":
        if not isinstance(width, str) or not WIDTH_PATTERN.fullmatch(width):
            err("width", "known width must be a positive decimal string; width 0 is an error")
        elif isinstance(dims, dict) and dims.get("packed") == []:
            err("width", "known width needs packed dimensions")
        elif packed_width is not None and int(width) != packed_width:
            err("width", "width %s does not match packed dimensions (%d)" % (width, packed_width))
        if "widthReason" in node:
            err("widthReason", "only allowed when width is not known")
    elif state in ("unknown", "unsupported"):
        if width is not None:
            err("width", "must be null when widthState is %s" % state)
        if "width" not in node:
            err("width", "must be explicitly null when widthState is %s" % state)
        if not _nonempty(node.get("widthReason")):
            err("widthReason", "a reason is required when width is not known")
    _type_param_errors(node, err)


def _type_param_errors(node, err):
    kind = node["typeKind"]
    if kind == "Ref":
        if not (isinstance(node.get("refKind"), str) and node["refKind"] in SPECS):
            err("refKind", "Ref needs the ID of a known node kind")
    elif "refKind" in node:
        err("refKind", "only allowed for Ref")
    if kind == "Record":
        fields = node.get("fields")
        if not isinstance(fields, list) or not all(_record_field_ok(f) for f in fields):
            err("fields", "Record needs a list of {name, typeRef, required}")
        elif len({f["name"] for f in fields}) != len(fields):
            err("fields", "Record field names must be unique")
    elif "fields" in node:
        err("fields", "only allowed for Record")
    if kind == "Quantity" and node.get("unit") is not None and not _unit_known(node["unit"]):
        err("unit", "Quantity unit must be a listed unit, optionally with a k/M/G/m/u/n/p prefix")


def _record_field_ok(field):
    return isinstance(field, dict) and set(field) == {"name", "typeRef", "required"} \
        and _nonempty(field["name"]) and _is_id(field["typeRef"]) and isinstance(field["required"], bool)


def _unit_known(unit):
    if not isinstance(unit, str):
        return False
    return unit in QUANTITY_UNITS or (unit[:1] in UNIT_PREFIXES and unit[1:] in PREFIXABLE_UNITS)


def _selection_errors(sel, err):
    kind = sel.get("kind") if isinstance(sel, dict) else None
    if kind not in ENUMS["selectionKind"]:
        err("selection", "kind must be one of %s" % ", ".join(ENUMS["selectionKind"]))
        return
    expected = {"whole": set(), "packed_slice": {"left", "right"}, "unpacked_index": {"index"},
                "dynamic": {"certainty", "low", "high"}}[kind]
    extra = set(sel) - {"kind"}
    if kind == "dynamic":
        certainty = sel.get("certainty")
        valid = extra == expected or (extra == {"certainty"} and certainty == "unknown")
        if certainty == "conservative" and extra != expected:
            err("selection", "conservative dynamic select needs a candidate range (low and high)")
            return
    else:
        valid = extra == expected
    if not valid:
        err("selection", "%s selection needs exactly %s" % (kind, sorted(expected) or "no extra fields"))
        return
    for field in ("left", "right", "index", "low", "high"):
        if field in sel and not _is_int(sel[field]):
            err("selection." + field, "must be an integer")
    if kind == "dynamic" and sel["certainty"] not in ("conservative", "unknown"):
        err("selection.certainty", "dynamic select must be conservative or unknown")
    if kind == "dynamic" and sel["certainty"] == "conservative" and _is_int(sel.get("low")) \
            and _is_int(sel.get("high")) and sel["low"] > sel["high"]:
        err("selection", "candidate range is inverted")


DECLARED_RANGE_KEYS = ("sourceDeclaredRange", "targetDeclaredRange")


def _declared_range_errors(rng, length, path, err):
    if not isinstance(rng, dict) or set(rng) != {"left", "right"} or not _is_int(rng["left"]) or not _is_int(rng["right"]):
        err(path, "needs exactly integer left and right")
    elif _is_int(length) and length >= 1 and abs(rng["left"] - rng["right"]) + 1 != length:
        err(path, "declared range width does not match segment length %d" % length)


def _conversion_errors(node, err):
    if not isinstance(node["conversion"], str) or node["conversion"] not in CONVERSIONS:
        err("conversion", "must be one of %s" % ", ".join(sorted(CONVERSIONS)))
    for field in ("sourceEndpointId", "targetEndpointId"):
        if not _is_id(node[field]):
            err(field, "must be an ID")
    widths = []
    for field in ("sourceWidth", "targetWidth"):
        w = node[field]
        if w == "unknown":
            widths.append(None)
        elif type(w) is int and w > 0:
            widths.append(w)
        else:
            err(field, "must be a positive integer or unknown")
            widths.append(None)
    known = all(w is not None for w in widths)
    if node["widthState"] != ("known" if known else "unknown"):
        err("widthState", "must be known only when both widths are known integers")
    if known:
        sw, tw = widths
        if node["conversion"] in ("sign_extend", "zero_extend") and tw < sw:
            err("conversion", "%s cannot narrow %d to %d" % (node["conversion"], sw, tw))
        if node["conversion"] == "truncate" and tw > sw:
            err("conversion", "truncate cannot widen %d to %d" % (sw, tw))


def _connection_errors(node, err):
    for field in ("sourceEndpoints", "targetEndpoints"):
        if not _id_list(node[field]) or not node[field]:
            err(field, "must be a non-empty list of IDs")
    conv = node["conversion"]
    widths = None
    if not isinstance(conv, dict) or set(conv) != {"kind", "sourceWidth", "targetWidth"} \
            or conv["kind"] not in ENUMS["conversion"]:
        err("conversion", "needs kind, sourceWidth and targetWidth")
    else:
        for field in ("sourceWidth", "targetWidth"):
            v = conv[field]
            if v is not None and not (isinstance(v, str) and WIDTH_PATTERN.fullmatch(v)):
                err("conversion." + field, "must be a positive decimal string or null (unknown)")
        if all(isinstance(conv[f], str) and WIDTH_PATTERN.fullmatch(conv[f]) for f in ("sourceWidth", "targetWidth")):
            widths = (int(conv["sourceWidth"]), int(conv["targetWidth"]))
            rule = {"none": widths[0] == widths[1], "sign_extend": widths[1] > widths[0],
                    "zero_extend": widths[1] > widths[0], "truncate": widths[1] < widths[0], "cast": True}
            if not rule[conv["kind"]]:
                err("conversion", "%s cannot map width %d to %d" % (conv["kind"], widths[0], widths[1]))
    if not isinstance(node["bitMapping"], list):
        err("bitMapping", "must be a list of segments")
    else:
        keys = set(SEGMENT_KEYS)
        target_ranges = {}
        for i, seg in enumerate(node["bitMapping"]):
            p = "bitMapping[%d]" % i
            if not isinstance(seg, dict) or not keys <= set(seg) <= keys | set(DECLARED_RANGE_KEYS):
                err(p, "segment needs exactly %s, optionally with %s" % (sorted(keys), list(DECLARED_RANGE_KEYS)))
                continue
            for key in DECLARED_RANGE_KEYS:
                if key in seg:
                    _declared_range_errors(seg[key], seg.get("length"), p + "." + key, err)
            if not _is_id(seg["sourceEndpointId"]) or not _is_id(seg["targetEndpointId"]):
                err(p, "endpoint IDs must be IDs")
            else:
                if seg["sourceEndpointId"] not in node["sourceEndpoints"]:
                    err(p + ".sourceEndpointId", "must be one of this connection's sourceEndpoints")
                if seg["targetEndpointId"] not in node["targetEndpoints"]:
                    err(p + ".targetEndpointId", "must be one of this connection's targetEndpoints")
            for f in ("sourceLsbOffset", "targetLsbOffset"):
                if not _is_int(seg[f]) or seg[f] < 0:
                    err(p + "." + f, "must be a non-negative integer")
            if not _is_int(seg["length"]) or seg["length"] < 1:
                err(p + ".length", "must be a positive integer (length 0 is an error)")
            if seg["order"] not in ENUMS["order"]:
                err(p + ".order", "must be forward or reverse")
            if widths is not None and all(_is_int(seg[f]) and seg[f] >= 0 for f in ("sourceLsbOffset", "targetLsbOffset")) \
                    and _is_int(seg["length"]) and seg["length"] >= 1:
                if seg["sourceLsbOffset"] + seg["length"] > widths[0]:
                    err(p + ".length", "exceeds the source width %d" % widths[0])
                if seg["targetLsbOffset"] + seg["length"] > widths[1]:
                    err(p + ".length", "exceeds the target width %d" % widths[1])
            if _is_id(seg["targetEndpointId"]) and _is_int(seg["targetLsbOffset"]) and seg["targetLsbOffset"] >= 0 \
                    and _is_int(seg["length"]) and seg["length"] >= 1:
                lo, hi = seg["targetLsbOffset"], seg["targetLsbOffset"] + seg["length"]
                ranges = target_ranges.setdefault(seg["targetEndpointId"], [])
                if any(lo < end and start < hi for start, end in ranges):
                    err(p, "target bits are already mapped by an earlier segment")
                ranges.append((lo, hi))
    _span_errors(node["sourceSpans"], err, "sourceSpans")


def _span_errors(spans, err, prefix="origin.sourceSpans"):
    if not isinstance(spans, list):
        err(prefix, "must be a list")
        return
    for i, span in enumerate(spans):
        path = "%s[%d]" % (prefix, i)
        if not isinstance(span, dict) or set(span) != set(SPAN_KEYS):
            err(path, "needs exactly artifactId, start and end")
        elif not _nonempty(span["artifactId"]) or not _is_int(span["start"]) or not _is_int(span["end"]) \
                or span["start"] < 0 or span["end"] <= span["start"]:
            err(path, "needs a non-empty artifactId and integers with 0 <= start < end")


def _origin_errors(node, err):
    origin = node.get("origin")
    keys = {"adapter", "version", "inputDigest", "sourceSpans", "reason", "generatedReason"}
    if not isinstance(origin, dict) or not keys >= set(origin) or not {"adapter", "version", "inputDigest", "sourceSpans"} <= set(origin):
        err("origin", "needs adapter, version, inputDigest, sourceSpans (reason optional)")
        return
    for f in ("adapter", "version"):
        if not _nonempty(origin[f]):
            err("origin." + f, "must be a non-empty string")
    if not isinstance(origin["inputDigest"], str) or DIGEST_PATTERN.fullmatch(origin["inputDigest"]) is None:
        err("origin.inputDigest", "must be a sha256 digest")
    _span_errors(origin["sourceSpans"], err)
    if isinstance(origin["sourceSpans"], list) and not origin["sourceSpans"] \
            and not (_nonempty(origin.get("reason")) or _nonempty(origin.get("generatedReason"))):
        err("origin.reason", "a node without source spans must state why it was generated")


def _evidence_problems(node):
    if not isinstance(node, dict) or node.get("layer") != "evidence":
        return []
    obs = node.get("observation")
    if not isinstance(obs, dict) or set(obs) != {"command", "input", "result"}:
        return ["observation needs exactly command, input and result"]
    return ["observation.%s must be a non-empty string" % k for k in ("command", "input", "result")
            if not _nonempty(obs[k])]


def validate_node(node):
    """Return a list of (path, message); empty means the node is well formed."""
    errors = []

    def err(path, message):
        errors.append((path, message))

    if not isinstance(node, dict):
        return [("", "node must be an object")]
    kind = node.get("kind")
    if not isinstance(kind, str) or kind not in SPECS:
        return [("kind", "unknown node kind %r" % (kind,))]
    required, _ = SPECS[kind]
    allowed = set(COMMON) | set(required) | set(OPTIONAL.get(kind, ()))
    if node.get("layer") == "intent":
        allowed.update(("specVersion", "basis"))
    if node.get("layer") == "evidence":
        allowed.add("observation")
    for field in sorted(set(node) - allowed):
        err(field, "unknown field (parser output never carries approval flags)")
    for field in COMMON + required:
        if field not in node and not (field in ("snapshotId", "profileId") and node.get("layer") == "intent")                 and field != "diagnosticRefs":
            err(field, "required field is missing")
    for message in _evidence_problems(node):
        err("observation", message)
    if errors:
        return errors
    if not _is_id(node["id"]):
        err("id", "invalid ID")
    if node.get("layer") == "intent":
        for field in ("specVersion", "basis"):
            if field in node and not _nonempty(node[field]):
                err(field, "must be non-empty")
    if node["layer"] not in LAYERS:
        err("layer", "must be one of %s" % ", ".join(LAYERS))
    if node["quality"] not in QUALITIES:
        err("quality", "must be one of %s" % ", ".join(QUALITIES))
    if node["layer"] != "intent":
        for f in ("snapshotId", "profileId"):
            if not _is_id(node.get(f)):
                err(f, "analysis results need a %s" % f)
    if "diagnosticRefs" in node and not _id_list(node["diagnosticRefs"]):
        err("diagnosticRefs", "must be a list of IDs")
    elif node.get("quality", "complete") != "complete" and not node.get("diagnosticRefs"):
        err("diagnosticRefs", "reduced quality needs a diagnostic reference")
    _origin_errors(node, err)

    _, refs = SPECS[kind]
    for field in refs:
        if field in node:
            value = node[field]
            is_list = field.endswith("Refs") or field in ("sourceEndpoints", "targetEndpoints")
            ok = _id_list(value) if is_list else (_is_id(value) or (value is None and field == "parentRef"))
            if not ok:
                err(field, "must be an ID%s" % (" list" if field.endswith("Refs") else ""))
    for field in required:
        if field.endswith("Refs") and field not in refs and not _id_list(node[field]) and field not in ("declarationRefs",):
            err(field, "must be a list of IDs")
    if kind == "DesignUnit":
        if not _nonempty(node["name"]):
            err("name", "must be non-empty")
        if node["unitKind"] not in ENUMS["unitKind"]:
            err("unitKind", "must be one of %s" % ", ".join(ENUMS["unitKind"]))
        if not _id_list(node["declarationRefs"]):
            err("declarationRefs", "must be a list of IDs")
    elif kind == "Instance":
        has_def, has_reason = "definitionRef" in node, "unresolvedReason" in node
        if has_def == has_reason:
            err("definitionRef", "exactly one of definitionRef or unresolvedReason is required")
        if has_reason and not _nonempty(node["unresolvedReason"]):
            err("unresolvedReason", "must be non-empty")
        segs = node["pathSegments"]
        if not isinstance(segs, list) or not segs or not all(_nonempty(s) for s in segs):
            err("pathSegments", "must be a non-empty list of strings")
        if not isinstance(node["parameterBindings"], dict):
            err("parameterBindings", "must be an object")
        if node["layer"] == "intent":
            err("layer", "Instance is an elaborated result and cannot be intent")
    elif kind in ("Port", "Signal"):
        if not _nonempty(node["name"]):
            err("name", "must be non-empty")
        field = "direction" if kind == "Port" else "storageKind"
        if node[field] not in ENUMS[field]:
            err(field, "must be one of %s" % ", ".join(ENUMS[field]))
        if kind == "Port" and (node["direction"] == "unsupported") != ("unsupportedReason" in node):
            err("unsupportedReason", "required exactly when direction is unsupported")
        elif kind == "Port" and "unsupportedReason" in node and not _nonempty(node["unsupportedReason"]):
            err("unsupportedReason", "must be non-empty")
    elif kind == "Type":
        _type_errors(node, err)
    elif kind == "Endpoint":
        _selection_errors(node["selection"], err)
    elif kind == "Connection":
        _connection_errors(node, err)
    elif kind == "Conversion":
        _conversion_errors(node, err)
    elif kind == "Process":
        if node["processKind"] not in ENUMS["processKind"]:
            err("processKind", "must be one of %s" % ", ".join(ENUMS["processKind"]))
    elif kind == "Assignment":
        if not _is_id(node["exprRef"]):
            err("exprRef", "must be an ID")
        if node["updatePhase"] not in ENUMS["updatePhase"]:
            err("updatePhase", "must be one of %s" % ", ".join(ENUMS["updatePhase"]))
    elif kind == "Domain":
        if node["domainKind"] not in ENUMS["domainKind"]:
            err("domainKind", "must be one of %s" % ", ".join(ENUMS["domainKind"]))
        if node["edge"] not in ENUMS["edge"]:
            err("edge", "must be one of %s" % ", ".join(ENUMS["edge"]))
    elif kind == "Operation":
        if node["layer"] != "intent":
            err("layer", "Operation derives from specification intent")
    elif kind == "Resource":
        if node["resourceKind"] not in ENUMS["resourceKind"]:
            err("resourceKind", "must be one of %s" % ", ".join(ENUMS["resourceKind"]))
        keys = node["identityKeys"]
        if not isinstance(keys, list) or not keys or not all(_nonempty(k) for k in keys):
            err("identityKeys", "must be a non-empty list of strings")
    elif kind == "Dependency":
        if node["dependencyKind"] not in ENUMS["dependencyKind"]:
            err("dependencyKind", "must be one of %s" % ", ".join(ENUMS["dependencyKind"]))
        if node["certainty"] not in ENUMS["certainty"]:
            err("certainty", "must be one of %s" % ", ".join(ENUMS["certainty"]))
    return errors


def _kind_problem(node, field, target):
    allowed = OWNER_KINDS.get(node["kind"]) if field == "ownerRef" else TARGET_KINDS.get(field)
    if allowed is None or target["kind"] in allowed:
        return None
    return "%s refers to a %s, expected %s" % (field, target["kind"], "/".join(allowed))


def validate_graph(nodes):
    """Check each node, then references, snapshot/profile consistency and instance parent cycles.

    Returns {"valid": [ids], "isolated": {id: [(path, message)]}}. Invalid nodes are isolated,
    never repaired. Dependency and connection cycles are legal and are not checked.
    """
    isolated, by_key = {}, {}
    for index, node in enumerate(nodes):
        errors = validate_node(node)
        key = (node["layer"], node["id"]) if isinstance(node, dict) and _is_id(node.get("id")) \
            and node.get("layer") in LAYERS else ("#", index)
        if key in by_key or key in isolated:
            errors = errors + [("id", "duplicate ID in layer")]
        if errors:
            isolated.setdefault(key, []).extend(errors)
        else:
            by_key[key] = node

    def refs_of(node):
        for field in SPECS[node["kind"]][1]:
            value = node.get(field)
            for ref in value if isinstance(value, list) else [value]:
                if ref is not None:
                    yield field, ref
        if node["kind"] == "Connection":
            for seg in node["bitMapping"]:
                yield "bitMapping", seg["sourceEndpointId"]
                yield "bitMapping", seg["targetEndpointId"]

    from collections import defaultdict, deque
    dependents = defaultdict(list)
    for key, node in list(by_key.items()):
        problems = []
        for field, ref in refs_of(node):
            target_key = (node["layer"], ref)
            dependents[target_key].append((key, field))
            target = by_key.get(target_key)
            if target is None:
                problems.append((field, "reference %s does not resolve to a valid node in layer %s" % (ref, node["layer"])))
            elif node["layer"] in ANALYSIS_LAYERS and \
                    (target["snapshotId"], target["profileId"]) != (node["snapshotId"], node["profileId"]):
                problems.append((field, "reference %s crosses snapshot/profile" % ref))
            elif _kind_problem(node, field, target):
                problems.append((field, _kind_problem(node, field, target)))
        if problems:
            isolated.setdefault(key, []).extend(problems)

    for key, node in by_key.items():
        if node["kind"] != "Instance" or key in isolated:
            continue
        seen, current = {key}, node
        while current is not None and current["kind"] == "Instance" and current["parentRef"] is not None:
            parent_key = (current["layer"], current["parentRef"])
            parent = by_key.get(parent_key)
            if parent is None:
                break
            if parent_key in seen:
                isolated.setdefault(key, []).append(("parentRef", "instance hierarchy cycle"))
                break
            seen.add(parent_key)
            current = parent
    # A reference to a structurally invalid, duplicate or cyclic node cannot
    # make its dependents valid. Propagate isolation without rescanning the graph.
    pending = deque(isolated)
    while pending:
        invalid = pending.popleft()
        for key, field in dependents[invalid]:
            if key not in isolated:
                isolated[key] = [(field, "reference %s/%s is isolated" % invalid)]
                pending.append(key)
    valid = [k for k in by_key if k not in isolated]
    return {"valid": valid, "isolated": isolated}


def candidate_schema():
    """Structural subset of the contract as JSON Schema; validate_node adds the cross-field rules."""
    id_ref = {"type": "string", "pattern": "^" + ID_PATTERN.pattern.replace("\\Z", "$")}
    props = {
        "id": id_ref, "kind": {"enum": sorted(SPECS)}, "layer": {"enum": list(LAYERS)},
        "snapshotId": id_ref, "profileId": id_ref,
        "origin": {"type": "object", "required": ["adapter", "version", "inputDigest", "sourceSpans"],
                   "additionalProperties": False,
                   "properties": {"adapter": {"type": "string", "minLength": 1}, "version": {"type": "string", "minLength": 1},
                                  "inputDigest": {"type": "string", "pattern": "^([a-f0-9]{64}|sha256:[a-f0-9]+)$"},
                                  "sourceSpans": {"type": "array", "items": {
                                      "type": "object", "required": list(SPAN_KEYS), "additionalProperties": False,
                                      "properties": {"artifactId": {"type": "string", "minLength": 1},
                                                     "start": {"type": "integer", "minimum": 0},
                                                     "end": {"type": "integer", "minimum": 1}}}},
                                  "reason": {"type": "string", "minLength": 1},
                                  "generatedReason": {"type": "string", "minLength": 1}}},
        "quality": {"enum": list(QUALITIES)}, "diagnosticRefs": {"type": "array", "items": id_ref, "uniqueItems": True},
    }
    enum_fields = {"unitKind": "unitKind", "direction": "direction", "storageKind": "storageKind",
                   "widthState": "widthState", "signedness": "signedness", "logicStates": "logicStates",
                   "processKind": "processKind", "updatePhase": "updatePhase", "domainKind": "domainKind",
                   "edge": "edge", "resourceKind": "resourceKind", "dependencyKind": "dependencyKind",
                   "certainty": "certainty"}
    def schema_ref(name):
        return {"$ref": "#/$defs/" + name}

    def object_schema(properties, required=None):
        return {"type": "object", "properties": properties, "required": list(required or properties),
                "additionalProperties": False}

    def array_of(items, **constraints):
        return {"type": "array", "items": items, **constraints}

    text = {"type": "string", "minLength": 1}
    integer = {"type": "integer"}
    natural = {"type": "integer", "minimum": 0}
    positive = {"type": "integer", "minimum": 1}
    ids = array_of(id_ref, uniqueItems=True)
    span = props["origin"]["properties"]["sourceSpans"]["items"]
    declared = object_schema({"left": integer, "right": integer})
    width_text = {"type": "string", "pattern": "^[1-9][0-9]*$"}
    nullable_width = {"anyOf": [width_text, {"type": "null"}]}
    selection = {"oneOf": [object_schema({"kind": {"const": "whole"}}),
                            object_schema({"kind": {"const": "packed_slice"}, "left": integer, "right": integer}),
                            object_schema({"kind": {"const": "unpacked_index"}, "index": integer}),
                            object_schema({"kind": {"const": "dynamic"}, "certainty": {"const": "unknown"}}),
                            object_schema({"kind": {"const": "dynamic"}, "certainty": {"enum": ["unknown", "conservative"]},
                                           "low": integer, "high": integer})]}
    segment_props = {"sourceEndpointId": id_ref, "targetEndpointId": id_ref, "sourceLsbOffset": natural,
                     "targetLsbOffset": natural, "length": positive, "order": {"enum": list(ENUMS["order"])},
                     "sourceDeclaredRange": declared, "targetDeclaredRange": declared}
    segment = object_schema(segment_props, ("sourceEndpointId", "targetEndpointId", "sourceLsbOffset",
                                           "targetLsbOffset", "length", "order"))
    connection_conversion = object_schema({"kind": {"enum": list(ENUMS["conversion"])},
                                          "sourceWidth": nullable_width, "targetWidth": nullable_width})
    dimension = object_schema({"packed": array_of(declared),
                               "unpacked": array_of(object_schema({"count": positive,
                                   "direction": {"enum": list(ENUMS["indexDirection"])}}))})
    field_schemas = {
        "name": text, "declarationRefs": ids, "parameterRefs": ids, "portRefs": ids,
        "definitionRef": id_ref, "unresolvedReason": text, "parentRef": {"anyOf": [id_ref, {"type": "null"}]},
        "pathSegments": array_of(text, minItems=1), "parameterBindings": {"type": "object"},
        "ownerRef": id_ref, "typeRef": id_ref, "domainRefs": ids, "unsupportedReason": text,
        "typeKind": {"enum": list(TYPE_KINDS)}, "width": nullable_width, "widthReason": text,
        "dimensions": dimension, "unit": {"anyOf": [text, {"type": "null"}]}, "domain": {"anyOf": [text, {"type": "null"}]},
        "refKind": {"enum": sorted(SPECS)}, "fields": array_of(object_schema({"name": text, "typeRef": id_ref,
                                                                                "required": {"type": "boolean"}})),
        "instanceRef": id_ref, "portOrSignalRef": id_ref, "selection": selection,
        "sourceEndpoints": array_of(id_ref, minItems=1, uniqueItems=True),
        "targetEndpoints": array_of(id_ref, minItems=1, uniqueItems=True),
        "bitMapping": array_of(segment), "sourceSpans": array_of(span),
        "eventRefs": ids, "assignmentRefs": ids, "targetRef": id_ref, "exprRef": id_ref,
        "guardRefs": ids, "processRef": id_ref, "signalRef": id_ref, "relationRefs": ids,
        "phaseRefs": ids, "resourceRefs": ids, "effectRefs": ids,
        "identityKeys": array_of(text, minItems=1), "fromRef": id_ref, "toRef": id_ref,
        "connectionRef": id_ref, "sourceEndpointId": id_ref, "targetEndpointId": id_ref,
        "sourceWidth": {"anyOf": [positive, {"const": "unknown"}]},
        "targetWidth": {"anyOf": [positive, {"const": "unknown"}]},
    }
    branches = []
    for kind, (required, _) in sorted(SPECS.items()):
        kind_props = {"kind": {"const": kind}}
        for field in required:
            if field in enum_fields:
                kind_props[field] = {"enum": list(ENUMS[enum_fields[field]])}
            elif field == "conversion":
                kind_props[field] = connection_conversion if kind == "Connection" else {"enum": ["sign_extend", "zero_extend", "truncate", "cast"]}
            else:
                kind_props[field] = field_schemas[field]
        for field in OPTIONAL.get(kind, ()):
            kind_props[field] = field_schemas[field]
        allowed = set(COMMON) | set(required) | set(OPTIONAL.get(kind, ())) | {"observation", "specVersion", "basis"}
        constraints = []
        if kind == "Instance":
            constraints.append({"oneOf": [{"required": ["definitionRef"], "not": {"required": ["unresolvedReason"]}},
                                          {"required": ["unresolvedReason"], "not": {"required": ["definitionRef"]}}]})
        if kind == "Port":
            constraints.append({"if": {"properties": {"direction": {"const": "unsupported"}}},
                                "then": {"required": ["unsupportedReason"]},
                                "else": {"not": {"required": ["unsupportedReason"]}}})
        if kind == "Type":
            constraints.append({"if": {"properties": {"widthState": {"const": "known"}}},
                                "then": {"required": ["width"], "properties": {"width": width_text},
                                         "not": {"required": ["widthReason"]}},
                                "else": {"required": ["width", "widthReason"], "properties": {"width": {"type": "null"}}}})
            for type_kind, field in (("Ref", "refKind"), ("Record", "fields")):
                constraints.append({"if": {"properties": {"typeKind": {"const": type_kind}}},
                                    "then": {"required": [field]}, "else": {"not": {"required": [field]}}})
        if kind == "Conversion":
            kind_props["widthState"] = {"enum": ["known", "unknown"]}
        if kind == "Operation":
            kind_props["layer"] = {"const": "intent"}
        branch = {"required": list(required), "properties": kind_props, "propertyNames": {"enum": sorted(allowed)}}
        if constraints:
            branch["allOf"] = constraints
        branches.append({"if": {"properties": {"kind": {"const": kind}}}, "then": branch})
    branches.append({"if": {"properties": {"layer": {"const": "evidence"}}},
                     "then": {"required": ["observation"], "properties": {"observation": object_schema({
                         "command": text, "input": text, "result": text})}},
                     "else": {"not": {"required": ["observation"]}}})
    branches.append({"if": {"properties": {"layer": {"const": "intent"}}},
                     "then": {"properties": {"specVersion": text, "basis": text}},
                     "else": {"not": {"anyOf": [{"required": ["specVersion"]}, {"required": ["basis"]}]}}})
    ref = {"type": "object", "required": ["layer", "id"], "additionalProperties": False,
           "dependentRequired": {"snapshotId": ["profileId"], "profileId": ["snapshotId"]},
           "properties": {"layer": {"enum": list(LAYERS)}, "id": id_ref,
                          "snapshotId": id_ref, "profileId": id_ref},
           "allOf": [{"if": {"properties": {"layer": {"const": "intent"}}},
                      "then": {"not": {"required": ["snapshotId"]}}}]}
    defs = {
        "ref": ref,
        "node": {"type": "object", "required": ["id", "kind", "layer"],
                 "properties": {"id": {"type": "string", "minLength": 1}, "kind": {"type": "string", "minLength": 1},
                                "layer": {"enum": list(LAYERS)},
                                "snapshotId": {"type": "string", "minLength": 1}, "profileId": {"type": "string", "minLength": 1},
                                "origin": {"type": "object", "required": ["adapter", "inputDigest"]},
                                "quality": {"enum": list(QUALITIES)},
                                "diagnosticRefs": {"type": "array", "items": {"type": "string"}}},
                 "allOf": [{"if": {"properties": {"layer": {"enum": ["syntax", "elaborated", "evidence"]}}},
                            "then": {"required": ["snapshotId", "profileId", "origin"],
                                     "not": {"anyOf": [{"required": ["approved"]}, {"required": ["approval"]},
                                                       {"required": ["approvedBy"]}, {"required": ["approvalState"]}]}}}]},
        "mappingCandidate": {"type": "object", "required": ["id", "fromRef", "toRef", "basis"],
                             "properties": {"id": {"type": "string", "minLength": 1}, "kind": {"const": "MappingCandidate"},
                                            "fromRef": {"$ref": "#/$defs/ref"}, "toRef": {"$ref": "#/$defs/ref"},
                                            "basis": {"enum": ["structural", "name", "trace"]}, "traceRef": {"type": "string"},
                                            "functionalMatch": {"enum": ["unknown", "unverified"]}}},
    }
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "https://sael.local/schemas/semiconductor-ir-candidate.schema.json",
            "title": "Semiconductor IR candidate (docs/89 8.1 node/mapping defs, 8.2 common record, 8.3 node types; not merged into record.schema.json)",
            "type": "object", "required": list(COMMON[:3]) + ["origin", "quality", "diagnosticRefs"],
            "properties": props, "additionalProperties": True, "$defs": defs, "allOf": branches}

ANALYSIS_LAYERS = ("syntax", "elaborated", "evidence")
APPROVAL_FIELDS = ("approved", "approval", "approvedBy", "approvalState", "reviewId", "lifecycle", "reviewStatus")
MAPPING_BASES = ("structural", "name", "trace")
FUNCTIONAL_STATES = ("unknown", "unverified")


class IRError(ValueError):
    """IRError(message) or IRError(rule, message)."""

    def __init__(self, *args):
        if len(args) == 2:
            self.rule, message = args
        else:
            self.rule, message = None, (args[0] if args else "")
        super().__init__(message)


def _text(node, key):
    v = node.get(key)
    if not isinstance(v, str) or not v:
        raise IRError(f"{key} は必須の非空文字列")
    return v


def validate_store_node(node):
    if not isinstance(node, dict):
        raise IRError("node はobject")
    _text(node, "id")
    if not _is_id(node["id"]):
        raise IRError("id は有効なレイヤ内識別子が必要")
    kind = _text(node, "kind")
    if kind not in SPECS and not (kind == "OperationCombinationCase" and node.get("layer") == "intent"):
        raise IRError("kind 不正")
    layer = node.get("layer")
    if layer not in LAYERS:
        raise IRError(f"layer 不正: {layer!r}")
    for f in APPROVAL_FIELDS:
        if f in node:
            raise IRError("承認は Review の鎖から導出する。レコードに承認欄を置かない: " + f)
    if layer == "intent" and kind in SPECS:
        _text(node, "specVersion")
        _text(node, "basis")
        missing = [f for f in SPECS[kind][0] if f not in node]
        if missing:
            raise IRError(f"intent の {kind} は必須項目が不足: {missing}")
    if layer in ANALYSIS_LAYERS:
        _text(node, "snapshotId")
        _text(node, "profileId")
        if not all(_is_id(node[k]) for k in ("snapshotId", "profileId")):
            raise IRError("snapshotId/profileId は有効な識別子が必要")
        refs = node.get("diagnosticRefs")
        if not _id_list(refs) or len(refs) != len(set(refs)):
            raise IRError("diagnosticRefs は重複のない ID 配列が必要")
        if node.get("quality") not in QUALITIES:
            raise IRError("解析レイヤは quality が必須（未指定は未判定として扱わない）")
        origin = node.get("origin")
        if not isinstance(origin, dict):
            raise IRError("解析レイヤは origin が必須")
        origin_errors = []
        _origin_errors(node, lambda path, message: origin_errors.append(path + ": " + message))
        if origin_errors:
            raise IRError("IR-ORIGIN", origin_errors[0])
        _text(origin, "adapter")
        _text(origin, "version")
        if not isinstance(origin.get("inputDigest"), str) or DIGEST_PATTERN.fullmatch(origin["inputDigest"]) is None:
            raise IRError("origin.inputDigest は sha256 digest が必要")
        spans, errors = origin.get("sourceSpans"), []
        _span_errors(spans, lambda path, message: errors.append(f"{path}: {message}"))
        if errors:
            raise IRError("IR-SPAN", errors[0])
        if not spans and not (_nonempty(origin.get("reason")) or _nonempty(origin.get("generatedReason"))):
            raise IRError("IR-SPAN", "原文位置の無いノードには生成理由が必要")
        if node["quality"] != "complete" and not node.get("diagnosticRefs"):
            raise IRError("品質低下には diagnosticRefs が必要")
        problems = _evidence_problems(node)
        if problems:
            raise IRError("IR-EVIDENCE", problems[0])
    return node


class IRStore:
    def __init__(self, traces=()):
        self._nodes = {}
        self._mappings = {}
        self._node_keys_by_id = {}
        self._mapping_ids_by_node = {}
        self._traces = frozenset(traces)

    @staticmethod
    def _key(node):
        if node["layer"] in ANALYSIS_LAYERS:
            return (node["layer"], node["snapshotId"], node["profileId"], node["id"])
        return (node["layer"], None, None, node["id"])

    def _matches(self, layer, node_id):
        return self._node_keys_by_id.get((layer, node_id), ())

    def _single(self, layer, node_id):
        keys = self._matches(layer, node_id)
        if len(keys) > 1:
            raise IRError(f"解析ID {node_id} は複数の snapshot/profile にある。版を指定して参照する")
        return keys[0] if keys else None

    def add(self, node):
        validate_store_node(node)
        key = self._key(node)
        if key in self._nodes:
            raise IRError(f"同一レイヤ・同一版の同名レコードは上書き不可: {key}")
        self._nodes[key] = copy.deepcopy(node)
        self._node_keys_by_id.setdefault((node["layer"], node["id"]), []).append(key)
        return key

    def _resolve_ref(self, ref):
        if not isinstance(ref, dict) or not set(ref) <= {"layer", "id", "snapshotId", "profileId"}:
            raise IRError("参照は layer と id を持つ object が必要")
        layer, node_id = ref.get("layer"), ref.get("id")
        if layer not in LAYERS or not _is_id(node_id):
            raise IRError("参照の layer/id が不正")
        scoped = "snapshotId" in ref or "profileId" in ref
        if scoped:
            if layer == "intent" or not _is_id(ref.get("snapshotId")) or not _is_id(ref.get("profileId")):
                raise IRError("解析参照には snapshotId と profileId の両方が必要")
            key = (layer, ref["snapshotId"], ref["profileId"], node_id)
            return key if key in self._nodes else None
        return self._single(layer, node_id)

    def get(self, layer, node_id, snapshot_id=None, profile_id=None):
        ref = {"layer": layer, "id": node_id}
        if snapshot_id is not None or profile_id is not None:
            ref.update(snapshotId=snapshot_id, profileId=profile_id)
        key = self._resolve_ref(ref)
        return copy.deepcopy(self._nodes[key]) if key else None

    def same_id(self, node_id):
        result = {}
        for layer in LAYERS:
            key = self._single(layer, node_id)
            if key:
                result[layer] = copy.deepcopy(self._nodes[key])
        return result

    def add_mapping(self, mapping):
        if not isinstance(mapping, dict):
            raise IRError("mapping はobject")
        mid = _text(mapping, "id")
        if mid in self._mappings:
            raise IRError(f"mapping 重複: {mid}")
        if mapping.get("kind", "MappingCandidate") != "MappingCandidate":
            raise IRError("kind は MappingCandidate")
        refs = []
        for k in ("fromRef", "toRef"):
            r = mapping.get(k)
            key = self._resolve_ref(r)
            if key is None:
                raise IRError(f"{k} が存在しないノードを指す")
            refs.append(self._nodes[key])
        a, b = refs
        if a["layer"] == b["layer"]:
            raise IRError("MappingCandidate はレイヤ間の対応のみ")
        if a["layer"] in ANALYSIS_LAYERS and b["layer"] in ANALYSIS_LAYERS and (
            (a["snapshotId"], a["profileId"]) != (b["snapshotId"], b["profileId"])
        ):
            raise IRError("異なる snapshot/profile の混用は不可")
        if mapping.get("basis") not in MAPPING_BASES:
            raise IRError("basis 不正")
        if mapping.get("basis") == "trace":
            if _text(mapping, "traceRef") not in self._traces:
                raise IRError(f"traceRef は既存の Trace を指さない: {mapping['traceRef']}")
        fm = mapping.get("functionalMatch", "unknown")
        if fm not in FUNCTIONAL_STATES:
            raise IRError("構造一致を機能一致として確定できない")
        if any(f in mapping for f in APPROVAL_FIELDS):
            raise IRError("MappingCandidate に承認フラグを付けない")
        stored = copy.deepcopy(dict(mapping, kind="MappingCandidate", functionalMatch=fm))
        for field, node in zip(("fromRef", "toRef"), refs):
            if node["layer"] in ANALYSIS_LAYERS:
                stored[field].update(snapshotId=node["snapshotId"], profileId=node["profileId"])
        self._mappings[mid] = stored
        for field in ("fromRef", "toRef"):
            key = self._resolve_ref(stored[field])
            self._mapping_ids_by_node.setdefault(key, []).append(mid)
        return mid

    def mappings_for(self, layer, node_id, snapshot_id=None, profile_id=None):
        ref = {"layer": layer, "id": node_id}
        if snapshot_id is not None or profile_id is not None:
            ref.update(snapshotId=snapshot_id, profileId=profile_id)
        key = self._resolve_ref(ref)
        if key is None:
            return []
        return [copy.deepcopy(self._mappings[mid]) for mid in self._mapping_ids_by_node.get(key, ())]


def id_scope(layer):
    """intent ids are canonical (project-wide, docs/19 3); analysis-layer ids are scoped to one snapshot/profile."""
    if layer == "intent":
        return "canonical"
    if layer in ANALYSIS_LAYERS:
        return "analysis"
    raise IRError("IR-ID", f"layer 不正: {layer!r}")


def resolve_anchor(ref, anchors):
    """Resolve only against the persistent anchor registry (docs/19 Anchor); an analysis id is never an anchor.

    Returns the anchor, or None (unknown) when ref is not a registered anchor id.
    """
    if not isinstance(ref, str) or not isinstance(anchors, dict):
        return None
    return anchors.get(ref)


def make_node(kind,sourceSpans=None, reason=None, layer="syntax", snapshotId=None, profileId=None, adapter="ir"):
    spans = list(sourceSpans or [])
    if not spans and not reason:
        raise IRError("IR-SPAN", "原文位置の無いノードには生成理由が必要")
    digest = sha256(json.dumps([kind, layer, snapshotId, profileId, spans, reason], sort_keys=True).encode()).hexdigest()
    origin = {"adapter": adapter, "version": "1", "inputDigest": digest, "sourceSpans": spans}
    if reason:
        origin["generatedReason"] = reason
    node = {"id": "N-" + digest[:12], "kind": kind, "layer": layer, "origin": origin}
    if snapshotId is not None:
        node["snapshotId"] = snapshotId
    if profileId is not None:
        node["profileId"] = profileId
    return node


def link(nodes):
    nodes = list(nodes)
    if len({(n.get("snapshotId"), n.get("profileId")) for n in nodes}) > 1:
        raise IRError("IR-XVERSION", "異なる snapshot/profile の混用は不可")
    return nodes


def unresolved_type(module, port):
    return {"kind": "Type", "typeKind": "Unknown", "width": None, "widthState": "unknown",
            "reason": "unresolved module %s: width of port %s is not defined" % (module, port)}


def load_manual_cases(path):
    """Read M2 manual operation-combination cases (docs/33-36) as intent-layer candidates.

    The cases carry their own specificationState/verificationState/executionState; none is
    promoted. Missing states stay "unknown" instead of being inferred.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list):
        raise IRError("cases が配列でない")
    nodes = []
    for case in cases:
        if not isinstance(case, dict):
            raise IRError("case はobject")
        _text(case, "id")
        ops = case.get("operations")
        if not isinstance(ops, list) or not ops or not all(isinstance(o, str) and o for o in ops):
            raise IRError("%s: operations が不正" % case["id"])
        node = {"id": case["id"], "kind": "OperationCombinationCase", "layer": "intent",
                "operations": list(ops), "relation": case.get("relation", "unknown"),
                "requirements": list(case.get("requirements", [])), "expected": case.get("expected"),
                "initial": case.get("initial"), "source": case.get("source", data.get("source")),
                "profile": case.get("profile", data.get("profile")),
                "specificationState": case.get("specificationState", "unknown"),
                "verificationState": case.get("verificationState", "unknown"),
                "executionState": case.get("executionState", "unknown")}
        validate_store_node(node)
        nodes.append(node)
    return nodes


SCHEMA = candidate_schema()
_VALIDATOR = Draft202012Validator({k: v for k, v in SCHEMA.items() if k != "allOf"})


def validate_record(record):
    """Return a list of (rule, message); empty means the record is acceptable."""
    if not isinstance(record, dict):
        return [("IR-FORM", "record must be an object")]
    problems = [("IR-FORM", error.message) for error in _VALIDATOR.iter_errors(record)]
    if problems:
        return problems
    if record["layer"] in ANALYSIS_LAYERS:
        for field in ("snapshotId", "profileId"):
            if field not in record:
                problems.append(("IR-SNAPSHOT", field + " is required for analysis results"))
    for field in sorted(set(APPROVAL_FIELDS) & record.keys()):
        problems.append(("IR-APPROVAL", "common IR records carry no approval flag: " + field))
    problems.extend(("IR-EVIDENCE", message) for message in _evidence_problems(record))
    origin = record["origin"]
    for span in origin["sourceSpans"]:
        if "start" in span and "end" in span and span["start"] >= span["end"]:
            problems.append(("IR-SPAN", "span start must be below exclusive end"))
    if not origin["sourceSpans"] and "generatedReason" not in origin and "reason" not in origin:
        problems.append(("IR-SPAN", "a record without sourceSpans needs origin.generatedReason"))
    if record["quality"] != "complete" and not record.get("diagnosticRefs"):
        problems.append(("IR-QUALITY", "non-complete quality needs diagnosticRefs"))
    return problems


def validate_records(records, diagnostics):
    """Check records plus id uniqueness per (layer, snapshot, profile) and same-version diagnostic refs.

    diagnostics maps diagnostic id -> (snapshotId, profileId).
    """
    problems, seen = [], set()
    for index, record in enumerate(records):
        local = validate_record(record)
        problems.extend((rule, "[%d] %s" % (index, message)) for rule, message in local)
        # Invalid shapes cannot safely participate in identity or reference lookup.
        if any(rule == "IR-FORM" for rule, _ in local):
            continue
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            continue
        key = (record.get("layer"), record.get("snapshotId"), record.get("profileId"), record["id"])
        if key in seen:
            problems.append(("IR-ID", "[%d] duplicate id within layer and snapshot: %s" % (index, record["id"])))
        seen.add(key)
        refs = record.get("diagnosticRefs")
        for ref in refs if isinstance(refs, list) else []:
            if diagnostics.get(ref) != (record.get("snapshotId"), record.get("profileId")):
                problems.append(("IR-XVERSION", "[%d] diagnosticRef missing or from another snapshot/profile: %s" % (index, ref)))
    return problems

# Connection and dependency records (docs/89 8.4).
# Pure, deterministic helpers. Anything the spec does not define is returned as
# "unknown"/"unjudged" rather than guessed.

ORDERS = {"forward", "reverse"}
CONVERSIONS = {"sign_extend", "zero_extend", "truncate", "cast"}
CERTAINTIES = {"conservative", "unknown"}
RESOLVED_NETS = {"tri", "triand", "trior", "wand", "wor", "trireg", "tri0", "tri1", "supply0", "supply1", "uwire"}
SEGMENT_KEYS = ("sourceEndpointId", "targetEndpointId", "sourceLsbOffset", "targetLsbOffset", "length", "order")


def _int(value, rule, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise IRError(rule, f"{name} must be an integer >= {minimum}")
    return value


def declared_range(left, right):
    left, right = _int(left, "range", "left", -(10**18)), _int(right, "range", "right", -(10**18))
    return {"left": left, "right": right, "width": abs(left - right) + 1, "descending": left >= right}


def index_to_offset(rng, index):
    """Declared index -> LSB-based offset. The LSB is the right-hand bound."""
    _int(index, "range", "index", -(10**18))
    delta = index - rng["right"] if rng["descending"] else rng["right"] - index
    if delta < 0 or delta >= rng["width"]:
        raise IRError("range", f"index {index} is outside [{rng['left']}:{rng['right']}]")
    return delta


def offset_to_index(rng, offset):
    _int(offset, "range", "offset")
    if offset >= rng["width"]:
        raise IRError("range", f"offset {offset} is outside width {rng['width']}")
    return rng["right"] + offset if rng["descending"] else rng["right"] - offset


def bit_segment(source, target, source_lsb, target_lsb, length, order="forward",
                source_range=None, target_range=None):
    """One bitMapping segment; keeps the declared-range back-conversion."""
    if not all(_is_id(v) for v in (source, target)):
        raise IRError("endpoint", "source and target endpoint IDs are required")
    if not isinstance(order, str) or order not in ORDERS:
        raise IRError("order", "order must be forward or reverse")
    seg = {"sourceEndpointId": source, "targetEndpointId": target,
           "sourceLsbOffset": _int(source_lsb, "offset", "sourceLsbOffset"),
           "targetLsbOffset": _int(target_lsb, "offset", "targetLsbOffset"),
           "length": _int(length, "length", "length", 1), "order": order}
    for side, lsb, rng in (("source", source_lsb, source_range), ("target", target_lsb, target_range)):
        if rng is None:
            continue
        if not isinstance(rng, dict) or not all(k in rng for k in ("left", "right", "width", "descending")) \
                or rng != declared_range(rng["left"], rng["right"]):
            raise IRError("range", f"{side} range must come from declared_range")
        if lsb + length > rng["width"]:
            raise IRError("offset", f"{side} segment exceeds declared width {rng['width']}")
        seg[side + "DeclaredRange"] = {"left": offset_to_index(rng, lsb + length - 1),
                                       "right": offset_to_index(rng, lsb)}
    return seg


def validate_bit_mapping(segments):
    """Returns diagnostics; a target bit must not be mapped twice."""
    diags, used = [], {}
    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            diags.append({"rule": "segment", "index": i, "message": "segment must be an object"})
            continue
        missing = [k for k in SEGMENT_KEYS if k not in seg]
        if missing:
            diags.append({"rule": "segment", "index": i, "message": "missing " + ",".join(missing)})
            continue
        if not isinstance(seg["order"], str) or seg["order"] not in ORDERS or type(seg["length"]) is not int \
                or seg["length"] < 1 or not all(_is_id(seg[k]) for k in ("sourceEndpointId", "targetEndpointId")) \
                or any(type(seg[f]) is not int or seg[f] < 0 for f in ("sourceLsbOffset", "targetLsbOffset")):
            diags.append({"rule": "segment", "index": i, "message": "invalid endpoint, order, offset or length"})
            continue
        errors = []
        for field in DECLARED_RANGE_KEYS:
            if field in seg:
                _declared_range_errors(seg[field], seg["length"], field, lambda path, message: errors.append(message))
        if errors:
            diags.append({"rule": "segment", "index": i, "message": "; ".join(errors)})
            continue
        lo, hi = seg["targetLsbOffset"], seg["targetLsbOffset"] + seg["length"]
        used.setdefault(seg["targetEndpointId"], []).append((lo, hi, i))
    # Sweep intervals per endpoint instead of comparing every pair of segments.
    reported = set()
    for ranges in used.values():
        furthest = None
        for lo, hi, i in sorted(ranges):
            if furthest is not None and lo < furthest[1]:
                previous, current = sorted((furthest[2], i))
                if current not in reported:
                    diags.append({"rule": "overlap", "index": current,
                                  "message": f"target bit {lo} already mapped by segment {previous}"})
                    reported.add(current)
            if furthest is None or hi > furthest[1]:
                furthest = (lo, hi, i)
    return sorted(diags, key=lambda d: d["index"])


def segment_bit_pairs(segment):
    """(source offset, target offset) per bit; reverse pairs source MSB with target LSB."""
    s, t, n = segment["sourceLsbOffset"], segment["targetLsbOffset"], segment["length"]
    if segment["order"] == "reverse":
        return [(s + n - 1 - k, t + k) for k in range(n)]
    return [(s + k, t + k) for k in range(n)]


def _width(w):
    return w if type(w) is int and w > 0 else None


def conversion_node(kind, source_endpoint, target_endpoint, source_width, target_width):
    """Separate conversion node; unknown widths stay "unknown", never 0."""
    if not isinstance(kind, str) or kind not in CONVERSIONS:
        raise IRError("conversion", f"unsupported conversion {kind!r}")
    if not all(_is_id(v) for v in (source_endpoint, target_endpoint)):
        raise IRError("endpoint", "source and target endpoint IDs are required")
    sw, tw = _width(source_width), _width(target_width)
    for name, raw, w in (("source", source_width, sw), ("target", target_width, tw)):
        if w is None and raw not in (None, "unknown"):
            raise IRError("width", f"{name} width must be a positive integer or unknown")
    if sw and tw:
        if kind in {"sign_extend", "zero_extend"} and tw < sw:
            raise IRError("conversion", f"{kind} cannot narrow {sw} to {tw}")
        if kind == "truncate" and tw > sw:
            raise IRError("conversion", f"truncate cannot widen {sw} to {tw}")
    return {"kind": "Conversion","conversion": kind, "sourceEndpointId": source_endpoint,
            "targetEndpointId": target_endpoint, "sourceWidth": sw or "unknown",
            "targetWidth": tw or "unknown", "widthState": "known" if sw and tw else "unknown"}


def dynamic_select(endpoint, candidate_lo=None, candidate_hi=None, certainty="conservative", width=None):
    if not _is_id(endpoint):
        raise IRError("endpoint", "endpoint ID is required")
    if not isinstance(certainty, str) or certainty not in CERTAINTIES:
        raise IRError("certainty", "certainty must be conservative or unknown")
    if certainty == "unknown" and candidate_lo is None and candidate_hi is None:
        return {"endpointId": endpoint, "candidateRange": None, "certainty": certainty}
    if candidate_lo is None or candidate_hi is None:
        raise IRError("candidate", "conservative select needs a candidate range")
    _int(candidate_lo, "candidate", "candidate_lo")
    _int(candidate_hi, "candidate", "candidate_hi")
    if candidate_lo > candidate_hi:
        raise IRError("candidate", "candidate range is inverted")
    if width is not None and candidate_hi >= _pos_width(width, "width"):
        raise IRError("candidate", f"candidate range exceeds width {width}")
    return {"endpointId": endpoint, "candidateRange": {"lsbOffset": candidate_lo, "msbOffset": candidate_hi},
            "certainty": certainty}


def lsb_offset(left, right, index):
    return index_to_offset(declared_range(left, right), index)


def declared_index(left, right, offset):
    return offset_to_index(declared_range(left, right), offset)


def _pos_width(value, name):
    if type(value) is not int or value < 1:
        raise IRError("width", f"{name} must be a positive integer")
    return value


def _check_value(value, width):
    if type(value) is not int or value < 0 or value >> width:
        raise IRError("value", f"value does not fit in {width} bits")


def sign_extend(value, from_width, to_width):
    _pos_width(from_width, "from_width"), _pos_width(to_width, "to_width")
    if to_width < from_width:
        raise IRError("conversion", f"sign_extend cannot narrow {from_width} to {to_width}")
    _check_value(value, from_width)
    if value >> (from_width - 1):
        value |= ((1 << to_width) - 1) ^ ((1 << from_width) - 1)
    return value


def zero_extend(value, from_width, to_width):
    _pos_width(from_width, "from_width"), _pos_width(to_width, "to_width")
    if to_width < from_width:
        raise IRError("conversion", f"zero_extend cannot narrow {from_width} to {to_width}")
    _check_value(value, from_width)
    return value


def truncate(value, from_width, to_width):
    _pos_width(from_width, "from_width"), _pos_width(to_width, "to_width")
    if to_width > from_width:
        raise IRError("conversion", f"truncate cannot widen {from_width} to {to_width}")
    _check_value(value, from_width)
    return value & ((1 << to_width) - 1)


def concat(parts):
    """parts: [(name, width)] MSB first. Returns total width and each part's LSB offset."""
    if not parts:
        raise IRError("concat", "concat needs at least one part")
    offset, placed = 0, []
    for name, width in reversed(list(parts)):
        placed.append({"name": name, "lsbOffset": offset, "length": _pos_width(width, "part width")})
        offset += width
    return {"width": offset, "parts": list(reversed(placed))}


def slice_bits(width, msb, lsb):
    """Normalized LSB-based slice of a [width-1:0] vector."""
    _pos_width(width, "width")
    if type(msb) is not int or type(lsb) is not int or lsb < 0 or msb < lsb or msb >= width:
        raise IRError("range", f"slice [{msb}:{lsb}] is outside [{width - 1}:0]")
    return {"lsbOffset": lsb, "length": msb - lsb + 1}


def select_dependency(width, index):
    """Constant index -> exactly that bit; anything else -> the whole range, conservative."""
    _pos_width(width, "width")
    if type(index) is int:
        if not 0 <= index < width:
            raise IRError("range", f"index {index} is outside [{width - 1}:0]")
        return {"lsbOffset": index, "length": 1, "certainty": "definite"}
    return {"lsbOffset": 0, "length": width, "certainty": "conservative"}


def connect(source_endpoint, target_endpoint, source_width, target_width, conversion=None,
            snapshot_id=None, profile_id=None, source_spans=(), reason=None, diagnostic_refs=(),
            source_range=None, target_range=None, order="forward"):
    """Connection node plus, when widths change, a separate conversion node.

    Differing known widths need an explicit conversion kind (none is guessed); unknown widths need a diagnostic
    reference and get no bitMapping. The bit correspondence of cast is not specified, so cast maps no bits and
    always needs a diagnostic reference.
    """
    if not all(_is_id(v) for v in (source_endpoint, target_endpoint)):
        raise IRError("endpoint", "source and target endpoint IDs are required")
    if not isinstance(order, str) or order not in ORDERS:
        raise IRError("order", "order must be forward or reverse")
    for width in (source_width, target_width):
        if _width(width) is None and width not in (None, "unknown"):
            raise IRError("width", "width must be a positive integer or unknown")
    known = _width(source_width) is not None and _width(target_width) is not None
    spans = list(source_spans)
    diagnostic_refs = list(diagnostic_refs)
    if not spans and not reason:
        raise IRError("IR-SPAN", "a connection without a source span needs a generated reason")
    if known and source_width != target_width and conversion in (None, "none"):
        raise IRError("conversion", f"widths {source_width} and {target_width} differ: conversion kind is required")
    if not known and not diagnostic_refs:
        raise IRError("width", "unknown width needs a diagnostic reference")
    kind = conversion or "none"
    if not isinstance(kind, str) or (kind != "none" and kind not in CONVERSIONS):
        raise IRError("conversion", f"unsupported conversion {kind!r}")
    if kind == "cast" and not diagnostic_refs:
        raise IRError("conversion", "cast bit correspondence is not specified: a diagnostic reference is required")
    mapping = []
    if known and kind != "cast":
        mapping = [bit_segment(source_endpoint, target_endpoint, 0, 0, min(source_width, target_width), order=order,
                               source_range=source_range, target_range=target_range)]
    quality = "complete" if known and kind != "cast" else "unresolved"
    digest = sha256(json.dumps([source_endpoint, target_endpoint, kind, source_width, target_width,
                                snapshot_id, profile_id, source_range, target_range, order,
                                spans, reason, diagnostic_refs], sort_keys=True).encode()).hexdigest()
    origin = {"adapter": "ir", "version": "1", "inputDigest": digest, "sourceSpans": spans}
    if reason:
        origin["reason"] = reason
    node = {"id": "CONN-" + digest[:12], "kind": "Connection", "layer": "elaborated",
            "snapshotId": snapshot_id, "profileId": profile_id, "origin": origin,
            "quality": quality, "diagnosticRefs": list(diagnostic_refs),
            "sourceEndpoints": [source_endpoint], "targetEndpoints": [target_endpoint], "bitMapping": mapping,
            "conversion": {"kind": kind, "sourceWidth": str(source_width) if _width(source_width) else None,
                           "targetWidth": str(target_width) if _width(target_width) else None},
            "sourceSpans": spans}
    conv = None
    if kind != "none":
        conv = conversion_node(kind, source_endpoint, target_endpoint, source_width, target_width)
        conv.update({"id": "CONV-" + digest[:12], "layer": "elaborated", "snapshotId": snapshot_id,
                     "profileId": profile_id, "origin": copy.deepcopy(origin), "quality": quality,
                     "diagnosticRefs": list(diagnostic_refs), "connectionRef": node["id"]})
    return {"connection": node, "conversionNode": conv}


def analyze_drivers(net_id, net_kind, drivers):
    """drivers: [{"id", "condition"?, "direction"?}]. No resolution or priority is inferred."""
    ids = [d["id"] for d in drivers]
    if len(set(ids)) != len(ids):
        raise IRError("driver", "duplicate driver id")
    conditions = [d.get("condition") for d in drivers]
    result = {"netId": net_id, "netKind": net_kind or "unknown", "driverIds": ids,
              "conditions": conditions, "singleDriverAssumed": False,
              "inout": any(d.get("direction") == "inout" for d in drivers),
              "resolution": "type-defined" if net_kind in RESOLVED_NETS else "unknown"}
    if len(drivers) > 1:
        result["diagnosticCandidate"] = {
            "rule": "multiple-driver", "status": "candidate", "netKind": result["netKind"],
            "conditions": conditions, "mutuallyExclusive": "unknown",
            "unconditionalDrivers": [d["id"] for d in drivers if not d.get("condition")]}
    return result


# ---- docs/89 8.5 pipeline ----
KINDS = {
    "DesignUnit": ("name", "unitKind", "declarationRefs", "parameterRefs", "portRefs"),
    "Instance": ("parentRef", "pathSegments", "parameterBindings"),
    "Port": ("ownerRef", "name", "direction", "typeRef", "domainRefs"),
    "Signal": ("ownerRef", "name", "typeRef", "storageKind"),
    "Type": ("typeKind", "widthState", "signedness", "logicStates", "dimensions"),
    "Endpoint": ("instanceRef", "portOrSignalRef", "selection"),
    "Connection": ("sourceEndpoints", "targetEndpoints", "bitMapping", "conversion", "sourceSpans"),
    "Conversion": ("connectionRef", "conversion", "sourceEndpointId", "targetEndpointId", "sourceWidth",
                   "targetWidth", "widthState"),
    "Process": ("ownerRef", "processKind", "eventRefs", "assignmentRefs"),
    "Assignment":("targetRef", "exprRef", "guardRefs", "updatePhase", "processRef"),
    "Domain": ("domainKind", "signalRef", "edge", "relationRefs"),
    "Operation": ("phaseRefs", "resourceRefs", "guardRefs", "effectRefs"),
    "Resource": ("ownerRef", "resourceKind", "identityKeys"),
    # the spec table names this field "kind", which collides with the node kind
    "Dependency": ("fromRef", "toRef", "dependencyKind", "certainty", "guardRefs"),
}
EXTRA_NODE_FIELDS = {"observation", "sourceSpans", "width", "widthReason", "refKind", "fields", "unit", "domain",
                     "unsupportedReason", "definitionRef", "unresolvedReason", "dependencyKind", "guardRefs"}
NODE_FIELDS = {k: set(COMMON) | set(KINDS[k]) | set(SPECS[k][0]) | set(OPTIONAL.get(k, ())) | EXTRA_NODE_FIELDS
               for k in KINDS}
QUALITY_RANK = {"complete": 0, "partial": 1, "unsupported": 2, "unresolved": 3}
DIRECTIONS = {"input", "output", "inout", "ref"}
STORAGE = {"net", "variable", "parameter"}
WIDTH_STATES = {"known", "unknown", "unsupported"}
SELECTIONS = {"whole", "packed_slice", "unpacked_index", "dynamic"}
DEP_KINDS = {"data", "control", "connect", "clock", "reset"}
CERTAINTY = {"conservative", "unknown"}
SPAN_LAYERS = {"syntax", "elaborated"}
READ_KINDS = ("Endpoint", "Port", "Signal")
NON_NULL_REFS = ("typeRef", "portOrSignalRef", "targetRef")
SINGLE_REFS = {"parentRef", "definitionRef", "ownerRef", "typeRef", "instanceRef", "portOrSignalRef",
               "targetRef", "exprRef", "processRef", "signalRef", "fromRef", "toRef", "connectionRef"}
LIST_REFS = {"declarationRefs", "parameterRefs", "portRefs", "domainRefs", "eventRefs", "assignmentRefs",
             "guardRefs", "relationRefs", "phaseRefs", "resourceRefs", "effectRefs",
             "sourceEndpoints", "targetEndpoints"}


def _ro(value):
    if isinstance(value, dict):
        return MappingProxyType({k: _ro(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_ro(v) for v in value)
    return value


def _plain(value):
    if isinstance(value, (dict, MappingProxyType)):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v) for v in value]
    return value


def _isint(v):
    return type(v) is int


def packed_width(dims):
    width = 1
    for d in dims:
        width *= abs(d["left"] - d["right"]) + 1
    return width


def normalize_slice(left, right, index_a, index_b):
    """Map declared indexes of packed dim [left:right] to LSB-based offsets (IR-D02)."""
    descending = left >= right

    def offset(i):
        return i - right if descending else right - i
    a, b = offset(index_a), offset(index_b)
    forward = (index_a >= index_b) == descending
    return {"lsbOffset": min(a, b), "length": abs(a - b) + 1, "order": "forward" if forward else "reverse",
            "declaredLeft": index_a, "declaredRight": index_b}


class Diag:
    __slots__ = ("code", "severity", "message", "nodeId", "quality")

    def __init__(self, code, message, node_id, severity="error", quality=None):
        self.code, self.message, self.nodeId, self.severity, self.quality = code, message, node_id, severity, quality


# ---- stage 1: format -------------------------------------------------------
def check_format(node, snapshot_id, profile_id):
    """Return error messages; non-empty means the node is quarantined."""
    if not isinstance(node, dict):
        return ["node is not an object"]
    errors, kind = [], node.get("kind")
    if not isinstance(node.get("id"), str) or not node.get("id"):
        errors.append("id must be a non-empty string")
    if not _one_of(kind, KINDS):
        return errors + ["unknown kind: %r" % (kind,)]
    unknown = sorted(set(node) - NODE_FIELDS[kind])
    if unknown:
        errors.append("unknown fields: " + ", ".join(unknown))
    if not _one_of(node.get("layer"), LAYERS):
        errors.append("layer must be one of intent/syntax/elaborated/evidence")
    if not _one_of(node.get("quality"), QUALITY_RANK):
        errors.append("quality must be complete/partial/unsupported/unresolved")
    if node.get("layer") != "intent":
        if node.get("snapshotId") != snapshot_id:
            errors.append("snapshotId differs from the snapshot being built")
        if node.get("profileId") != profile_id:
            errors.append("profileId differs from the snapshot being built")
    if not isinstance(node.get("origin"), dict):
        errors.append("origin must be an object")
    elif node.get("layer") != "intent":
        origin = node["origin"]
        for f in ("adapter", "version"):
            if not _nonempty(origin.get(f)):
                errors.append("origin.%s must be a non-empty string" % f)
        if not isinstance(origin.get("sourceSpans", []), list):
            errors.append("origin.sourceSpans must be a list")
        if not isinstance(origin.get("inputDigest"), str) or DIGEST_PATTERN.fullmatch(origin["inputDigest"]) is None:
            errors.append("origin.inputDigest must be a sha256 digest")
    errors.extend("parser output never carries approval flags: " + f for f in APPROVAL_FIELDS if f in node)
    if not isinstance(node.get("diagnosticRefs", []), list):
        errors.append("diagnosticRefs must be a list")
    for field in KINDS[kind]:
        if field not in node:
            errors.append("missing field: " + field)
    for field in NON_NULL_REFS:
        if field in node and node[field] is None:
            errors.append("%s must not be null" % field)
    for field in sorted(SINGLE_REFS):
        if node.get(field) is not None and not _is_id(node[field]):
            errors.append("%s must be an ID or null" % field)
    for field in sorted(LIST_REFS):
        if field in node and not _id_list(node[field]):
            errors.append("%s must be a list of ids" % field)
    if errors:
        return errors
    if kind in ("DesignUnit", "Port", "Signal") and not _nonempty(node["name"]):
        errors.append("name must be non-empty")
    if kind == "Instance" and node["layer"] == "intent":
        errors.append("Instance is an elaborated result and cannot be intent")
    if kind == "Operation" and node["layer"] != "intent":
        errors.append("Operation derives from specification intent")
    if kind == "Instance":
        if ("definitionRef" in node) == ("unresolvedReason" in node):
            errors.append("Instance needs exactly one of definitionRef or unresolvedReason")
        if not isinstance(node["pathSegments"], list) or not node["pathSegments"] \
                or not all(_nonempty(x) for x in node["pathSegments"]):
            errors.append("pathSegments must be a non-empty list of non-empty strings")
        if not isinstance(node["parameterBindings"], dict):
            errors.append("parameterBindings must be an object")
    elif kind == "Port":
        if not _one_of(node["direction"], DIRECTIONS | {"unsupported"}):
            errors.append("invalid port direction")
        elif node["direction"] == "unsupported" and node["quality"] == "complete":
            errors.append("unsupported direction must not be complete")
        elif (node["direction"] == "unsupported") != ("unsupportedReason" in node) \
                or ("unsupportedReason" in node and not _nonempty(node["unsupportedReason"])):
            errors.append("unsupportedReason is required exactly when direction is unsupported")
    elif kind == "Signal" and not _one_of(node["storageKind"], STORAGE):
        errors.append("storageKind must be net/variable/parameter")
    elif kind == "Type":
        errors += _check_type(node)
    elif kind == "Endpoint":
        errors += _check_selection(node["selection"])
    elif kind == "Connection":
        _connection_errors(node, lambda path, message: errors.append("%s: %s" % (path, message)))
    elif kind == "Conversion":
        _conversion_errors(node, lambda path, message: errors.append("%s: %s" % (path, message)))
    elif kind == "DesignUnit" and node["unitKind"] not in ENUMS["unitKind"]:
        errors.append("unitKind must be one of %s" % ", ".join(ENUMS["unitKind"]))
    elif kind == "Process" and node["processKind"] not in ENUMS["processKind"]:
        errors.append("processKind must be one of %s" % ", ".join(ENUMS["processKind"]))
    elif kind == "Assignment":
        if not _is_id(node["exprRef"]):
            errors.append("exprRef must be an ID")
        if node["updatePhase"] not in ENUMS["updatePhase"]:
            errors.append("updatePhase must be one of %s" % ", ".join(ENUMS["updatePhase"]))
    elif kind == "Domain":
        if node["domainKind"] not in ENUMS["domainKind"]:
            errors.append("domainKind must be one of %s" % ", ".join(ENUMS["domainKind"]))
        if node["edge"] not in ENUMS["edge"]:
            errors.append("edge must be one of %s" % ", ".join(ENUMS["edge"]))
    elif kind == "Resource":
        if node["resourceKind"] not in ENUMS["resourceKind"]:
            errors.append("resourceKind must be one of %s" % ", ".join(ENUMS["resourceKind"]))
        keys = node["identityKeys"]
        if not isinstance(keys, list) or not keys or not all(_nonempty(k) for k in keys):
            errors.append("identityKeys must be a non-empty list of non-empty strings")
    elif kind == "Dependency":
        if not _one_of(node["dependencyKind"], DEP_KINDS):
            errors.append("invalid dependencyKind")
        if node["certainty"] not in ENUMS["certainty"]:
            errors.append("certainty must be one of %s" % ", ".join(ENUMS["certainty"]))
    return errors


def _check_type(node):
    errors = []
    _type_errors(node, lambda path, message: errors.append("%s: %s" % (path, message)))
    return errors


def _check_selection(sel):
    if not isinstance(sel, dict) or not _one_of(sel.get("kind"), SELECTIONS):
        return ["selection.kind must be whole/packed_slice/unpacked_index/dynamic"]
    kind = sel["kind"]
    if kind == "packed_slice" and not (_isint(sel.get("left")) and _isint(sel.get("right"))):
        return ["packed_slice needs integer left/right"]
    if kind == "unpacked_index" and not _isint(sel.get("index")):
        return ["unpacked_index needs integer index"]
    if kind == "dynamic":
        if not _one_of(sel.get("certainty"), CERTAINTY):
            return ["dynamic selection needs certainty conservative/unknown"]
        if ("low" in sel) != ("high" in sel) or any(k in sel and not _isint(sel[k]) for k in ("low", "high")):
            return ["dynamic candidate range needs integer low and high"]
        if sel["certainty"] == "conservative" and "low" not in sel:
            return ["conservative dynamic selection needs a candidate range"]
        if "low" in sel and (sel["low"] < 0 or sel["low"] > sel["high"]):
            return ["dynamic candidate range is negative or inverted"]
    return []


# ---- stage 2: hierarchy ----------------------------------------------------
def hierarchy_cycles(nodes):
    """Instance ids on, or below, a parentRef cycle."""
    parent = {i: n.get("parentRef") for i, n in nodes.items() if n["kind"] == "Instance"}
    bad = set()
    for start in parent:
        seen, cur = [], start
        while cur in parent and cur not in seen:
            seen.append(cur)
            cur = parent[cur]
        if cur in seen:
            bad.update(seen[seen.index(cur):])
    changed = True
    while changed:
        changed = False
        for i, p in parent.items():
            if i not in bad and p in bad:
                bad.add(i)
                changed = True
    return bad


# ---- stages 2-4,6: per node reference-dependent checks ---------------------
def _refs(node):
    for field in sorted(SINGLE_REFS):
        if _is_id(node.get(field)):
            yield field, node[field]
    for field in sorted(LIST_REFS):
        values = node.get(field)
        for ref in values if isinstance(values, (list, tuple)) else ():
            if _is_id(ref):
                yield field, ref
    if node.get("kind") == "Type" and node.get("typeKind") == "Record":
        for field in node.get("fields", ()) if isinstance(node.get("fields"), (list, tuple)) else ():
            if isinstance(field, dict) and _is_id(field.get("typeRef")):
                yield "fieldTypeRef", field["typeRef"]
    if node.get("kind") == "Conversion":
        for field in ("sourceEndpointId", "targetEndpointId"):
            if _is_id(node.get(field)):
                yield field, node[field]


def check_node(node, nodes, artifacts):
    out, nid, kind = [], node["id"], node["kind"]
    for field, ref in _refs(node):
        if ref not in nodes:
            out.append(Diag("IR-REF", "%s refers to a missing or quarantined node: %s" % (field, ref),
                            nid, quality="unresolved"))
            continue
        problem = _kind_problem(node, field, nodes[ref])
        if problem:
            out.append(Diag("IR-REF-KIND", problem, nid, quality="unresolved"))
    if kind == "Instance":
        out += _check_instance(node, nodes)
    if kind in ("Port", "Signal"):
        t = nodes.get(node["typeRef"])
        if t is not None and t["kind"] != "Type":
            out.append(Diag("IR-TYPE", "typeRef does not refer to a Type", nid, quality="unresolved"))
        elif t is not None and t["widthState"] != "known":
            out.append(Diag("IR-TYPE-WIDTH", "width is %s: %s" % (t["widthState"], t.get("widthReason")), nid,
                            "warning", "unsupported" if t["widthState"] == "unsupported" else "partial"))
    if kind == "Type" and node["widthState"] == "unsupported":
        out.append(Diag("IR-TYPE-WIDTH", "unsupported type: " + str(node.get("widthReason")), nid, "warning",
                        "unsupported"))
    if kind == "Type" and node["typeKind"] == "Record":
        for field in node["fields"]:
            target = nodes.get(field["typeRef"])
            if target is None:
                out.append(Diag("IR-REF", "record field %s refers to a missing or quarantined type: %s"
                                % (field["name"], field["typeRef"]), nid, quality="unresolved"))
            elif target["kind"] != "Type":
                out.append(Diag("IR-REF-KIND", "record field %s refers to a %s, expected Type"
                                % (field["name"], target["kind"]), nid, quality="unresolved"))
    if kind == "DesignUnit":
        for ref in node["parameterRefs"]:
            target = nodes.get(ref)
            if target is not None and not (target["kind"] == "Signal" and target["storageKind"] == "parameter"):
                out.append(Diag("IR-PARAM", "parameterRefs entry is not a parameter signal: " + ref, nid,
                                quality="unresolved"))
    if kind == "Endpoint":
        out += _check_endpoint(node, nodes)
    if kind == "Connection":
        out += _check_connection_widths(node, nodes)
    return out + _check_spans(node, artifacts)


def _endpoint_width(nodes, ref):
    ep = nodes.get(ref)
    if ep is None or ep["kind"] != "Endpoint":
        return None
    target = nodes.get(ep["portOrSignalRef"])
    t = nodes.get(target.get("typeRef")) if target is not None else None
    if t is None or t["kind"] != "Type" or t["widthState"] != "known":
        return None
    sel = ep["selection"]
    if sel["kind"] == "whole":
        return int(t["width"])
    if sel["kind"] == "packed_slice":
        return abs(sel["left"] - sel["right"]) + 1
    return None


def _check_connection_widths(node, nodes):
    out, nid, conv = [], node["id"], node["conversion"]
    for side, refs, declared in (("source", node["sourceEndpoints"], conv["sourceWidth"]),
                                 ("target", node["targetEndpoints"], conv["targetWidth"])):
        undecided = [ref for ref in refs if _endpoint_width(nodes, ref) is None]
        if declared is None or undecided:
            out.append(Diag("IR-CONN-WIDTH-UNKNOWN", "%s width is not decided (declared %s, undecided endpoints %s)"
                            % (side, declared, undecided or "none"), nid, "warning", "partial"))
        for ref in refs:
            width = _endpoint_width(nodes, ref)
            if width is not None and declared is not None and int(declared) != width:
                out.append(Diag("IR-CONN-WIDTH", "%s width %s differs from endpoint %s width %d"
                                % (side, declared, ref, width), nid, quality="partial"))
    for seg in node["bitMapping"]:
        for ref, lsb, side in ((seg["sourceEndpointId"], seg["sourceLsbOffset"], "source"),
                               (seg["targetEndpointId"], seg["targetLsbOffset"], "target")):
            width = _endpoint_width(nodes, ref)
            if width is not None and lsb + seg["length"] > width:
                out.append(Diag("IR-CONN-RANGE", "%s segment [%d+%d] exceeds endpoint %s width %d"
                                % (side, lsb, seg["length"], ref, width), nid, quality="partial"))
    return out


def _check_instance(node, nodes):
    out, nid = [], node["id"]
    parent = node["parentRef"]
    if parent is not None and parent in nodes and nodes[parent]["kind"] != "Instance":
        out.append(Diag("IR-HIER", "parentRef does not refer to an Instance", nid, quality="unresolved"))
    ref = node.get("definitionRef")
    if ref is None:
        out.append(Diag("IR-DEF", "definition unresolved: " + node["unresolvedReason"], nid, "warning", "unresolved"))
        return out
    definition = nodes.get(ref)
    if definition is None:
        return out
    if definition["kind"] != "DesignUnit":
        return out + [Diag("IR-DEF", "definitionRef does not refer to a DesignUnit", nid, quality="unresolved")]
    declared = {nodes[r].get("name") for r in definition["parameterRefs"] if r in nodes}
    for name in sorted(node["parameterBindings"]):
        if name not in declared:
            out.append(Diag("IR-PARAM", "parameter binding is not declared by the definition: " + name, nid,
                            quality="unresolved"))
        elif node["parameterBindings"][name] is None:
            out.append(Diag("IR-PARAM-UNRESOLVED", "parameter value is not resolved: " + name, nid,
                            quality="unresolved"))
    return out


def _check_endpoint(node, nodes):
    out, nid, sel = [], node["id"], node["selection"]
    target = nodes.get(node["portOrSignalRef"])
    if target is None:
        return out
    if target["kind"] not in ("Port", "Signal"):
        return [Diag("IR-ENDPOINT", "portOrSignalRef must refer to a Port or Signal", nid, quality="unresolved")]
    inst = node["instanceRef"]
    if inst is not None and inst in nodes and nodes[inst]["kind"] != "Instance":
        out.append(Diag("IR-ENDPOINT", "instanceRef does not refer to an Instance", nid, quality="unresolved"))
    if inst is not None and inst in nodes and nodes[inst]["kind"] == "Instance":
        definition = nodes[inst].get("definitionRef")
        if definition is None:
            out.append(Diag("IR-ENDPOINT-UNDECIDED", "instance definition is unresolved; port ownership is not checked",
                            nid, "warning", "partial"))
        elif target["ownerRef"] != definition:
            out.append(Diag("IR-ENDPOINT", "%s belongs to %s, not to the instance definition %s"
                            % (node["portOrSignalRef"], target["ownerRef"], definition), nid, quality="unresolved"))
    if sel["kind"] == "whole":
        return out
    t = nodes.get(target["typeRef"])
    if t is None or t["kind"] != "Type":
        return out + [Diag("IR-SLICE-UNDECIDED", "selection cannot be checked: the target type is unresolved",
                           nid, "warning", "partial")]
    packed, unpacked = t["dimensions"].get("packed", []), t["dimensions"].get("unpacked", [])
    if sel["kind"] == "unpacked_index":
        if not unpacked or not 0 <= sel["index"] < unpacked[0]["count"]:
            out.append(Diag("IR-SLICE", "unpacked index is out of range or the type has no unpacked dimension",
                            nid, quality="unresolved"))
        return out
    if t["widthState"] != "known" or len(packed) != 1:
        return out + [Diag("IR-SLICE-UNDECIDED", "bounds not decidable: %d packed dimension(s), width %s"
                           % (len(packed), t["widthState"]), nid, "warning", "partial")]
    if sel["kind"] == "dynamic" and "low" not in sel:
        return out + [Diag("IR-SLICE-UNDECIDED", "dynamic selection has no candidate range", nid, "warning",
                           "partial")]
    left, right = ((sel["left"], sel["right"]) if sel["kind"] == "packed_slice"
                   else (sel["low"], sel["high"]))
    lo, hi = sorted((packed[0]["left"], packed[0]["right"]))
    if any(not lo <= i <= hi for i in (left, right)):
        out.append(Diag("IR-SLICE", "select is outside the declared packed range [%d:%d]"
                        % (packed[0]["left"], packed[0]["right"]), nid, quality="unresolved"))
    elif sel["kind"] == "packed_slice" and (left >= right) != (packed[0]["left"] >= packed[0]["right"]):
        out.append(Diag("IR-SLICE-DIRECTION", "select direction is opposite to the declared packed range",
                        nid, "warning", "partial"))
    return out


def _spans_of(node):
    spans = list(node["origin"].get("sourceSpans") or [])
    if node["kind"] == "Connection":
        spans += node.get("sourceSpans") or []
    return spans


def _is_generated(node):
    return _nonempty(node["origin"].get("generatedReason"))


def _check_spans(node, artifacts):
    if node["layer"] not in SPAN_LAYERS:
        return []
    nid, spans = node["id"], _spans_of(node)
    if not spans:
        if _is_generated(node):
            return []
        return [Diag("IR-SPAN", "no source span and not marked generated", nid, "warning", "partial")]
    if not isinstance(spans, list):
        return [Diag("IR-SPAN", "source spans must be a list", nid, quality="partial")]
    out = []
    for span in spans:
        ok = (isinstance(span, dict) and isinstance(span.get("artifactId"), str)
              and _isint(span.get("start")) and _isint(span.get("end")) and 0 <= span["start"] <= span["end"])
        if not ok:
            out.append(Diag("IR-SPAN", "malformed source span", nid, quality="partial"))
        elif span["artifactId"] not in artifacts:
            out.append(Diag("IR-SPAN", "span artifact is not known: " + span["artifactId"], nid, quality="partial"))
        elif span["end"] > artifacts[span["artifactId"]]["length"]:
            out.append(Diag("IR-SPAN", "span exceeds artifact length", nid, quality="partial"))
        elif artifacts[span["artifactId"]].get("digest") is not None \
                and node["origin"].get("inputDigest") != artifacts[span["artifactId"]]["digest"]:
            out.append(Diag("IR-DIGEST", "origin inputDigest differs from the source artifact digest", nid,
                            quality="partial"))
    return out


# ---- stage 5: dependencies -------------------------------------------------
def _endpoint_key(nodes, ref):
    ep = nodes.get(ref)
    if ep is None or ep["kind"] != "Endpoint":
        return ref, None
    key = ep["portOrSignalRef"]
    if ep["instanceRef"]:
        key = ep["instanceRef"] + "/" + key
    sel = ep["selection"]
    return key, (sel["certainty"] if sel["kind"] == "dynamic" else None)


def _merge_certainty(*values):
    return "unknown" if "unknown" in values else ("conservative" if "conservative" in values else None)


def build_dependencies(nodes):
    """Edges (from, to, kind, certainty, via) plus assignments whose read set is unknown."""
    edges, opaque = set(), set()
    for nid in sorted(nodes):
        n = nodes[nid]
        if n["kind"] == "Dependency":
            if n["fromRef"] in nodes and n["toRef"] in nodes:
                edges.add((_endpoint_key(nodes, n["fromRef"])[0], _endpoint_key(nodes, n["toRef"])[0],
                           n["dependencyKind"], n["certainty"], nid))
        elif n["kind"] == "Process":
            for a in n["assignmentRefs"]:
                if a not in nodes or nodes[a]["kind"] != "Assignment":
                    continue
                tk, tc = _endpoint_key(nodes, nodes[a]["targetRef"])
                for e in n["eventRefs"]:
                    if e in nodes and nodes[e]["kind"] in READ_KINDS:
                        ek, ec = _endpoint_key(nodes, e)
                        edges.add((ek, tk, "control", _merge_certainty(ec, tc), nid))
                    else:
                        opaque.add(a)
        elif n["kind"] == "Connection":
            for s in n["sourceEndpoints"]:
                for t in n["targetEndpoints"]:
                    (sk, sc), (tk, tc) = _endpoint_key(nodes, s), _endpoint_key(nodes, t)
                    edges.add((sk, tk, "connect", _merge_certainty(sc, tc), nid))
        elif n["kind"] == "Assignment":
            tk, tc = _endpoint_key(nodes, n["targetRef"])
            expr = n["exprRef"]
            if expr in nodes and nodes[expr]["kind"] in READ_KINDS:
                ek, ec = _endpoint_key(nodes, expr)
                edges.add((ek, tk, "data", _merge_certainty(ec, tc), nid))
            else:
                opaque.add(nid)
            for g in n["guardRefs"]:
                if g in nodes and nodes[g]["kind"] in READ_KINDS:
                    gk, gc = _endpoint_key(nodes, g)
                    edges.add((gk, tk, "control", _merge_certainty(gc, tc), nid))
                else:
                    opaque.add(nid)
    return sorted(edges, key=lambda e: tuple(str(x) for x in e)), sorted(opaque)


def _write_refs(node):
    kind = node.get("kind")
    if kind == "Assignment":
        return [node.get("targetRef")]
    if kind == "Connection":
        return list(node.get("targetEndpoints") or [])
    if kind == "Dependency":
        return [node.get("toRef")]
    return []


def _downstream(edges, keys):
    scope = set(keys)
    for key in keys:
        scope |= set(reachable({"dependencies": edges}, key))
    return scope


def _valid_scope(nodes, nid, edges):
    """Referrers of the node, plus the signals it writes and their downstream."""
    keys = {_endpoint_key(nodes, r)[0] for r in _write_refs(nodes[nid])
            if isinstance(r, str) and r in nodes and nodes[r]["kind"] in READ_KINDS}
    return sorted(set(_reverse_closure(nodes, {nid})) | _downstream(edges, keys))


def _quarantine_scope(entry, nid, valid, edges):
    """Affected scope of an isolated node: itself, the signals it names and their downstream."""
    seeds = {nid}
    if isinstance(entry, dict):
        seeds |= {r for _, r in _refs(entry) if isinstance(r, str) and r in valid}
    keys = {_endpoint_key(valid, s)[0] for s in seeds if s in valid and valid[s]["kind"] in READ_KINDS}
    return sorted(set(_reverse_closure(valid, seeds)) | _downstream(edges, keys))


def find_sccs(edges):
    """Iterative Tarjan; returns cyclic components only (size>1 or self loop)."""
    graph, self_loop = {}, set()
    for a, b, *_ in edges:
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set())
        if a == b:
            self_loop.add(a)
    index, low, on, stack, result, counter = {}, {}, set(), [], [], [0]
    for root in sorted(graph):
        if root in index:
            continue
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        work = [(root, iter(sorted(graph[root])))]
        while work:
            v, it = work[-1]
            descended = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(sorted(graph[w]))))
                    descended = True
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            if descended:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1 or v in self_loop:
                    result.append(sorted(comp))
    return sorted(result)


def reachable(snapshot, start, kinds=None):
    """Forward dependency closure; a visited set guarantees termination on cycles."""
    adj = {}
    for a, b, k, *_ in snapshot["dependencies"]:
        if kinds is None or k in kinds:
            adj.setdefault(a, []).append(b)
    seen, todo = set(), [start]
    while todo:
        for nxt in adj.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return sorted(seen)


# ---- indexes ---------------------------------------------------------------
def build_indexes(nodes, edges):
    idx = {"definitionToInstances": {}, "instanceToPorts": {}, "signalToDrivers": {}, "signalToLoads": {},
           "artifactToNodes": {}, "spanToNodes": {}}

    def add(name, key, value):
        bucket = idx[name].setdefault(key, [])
        if value not in bucket:
            bucket.append(value)
    instances = {i: n for i, n in nodes.items() if n["kind"] == "Instance"}
    for nid in sorted(nodes):
        n = nodes[nid]
        if n["kind"] == "Instance":
            idx["instanceToPorts"].setdefault(nid, [])
            if n.get("definitionRef") in nodes:
                add("definitionToInstances", n["definitionRef"], nid)
        elif n["kind"] == "Port":
            for inst, node in instances.items():
                if n["ownerRef"] in (inst, node.get("definitionRef")):
                    add("instanceToPorts", inst, nid)
        for s in _spans_of(n):
            if isinstance(s, dict) and "artifactId" in s:
                add("artifactToNodes", s["artifactId"], nid)
                add("spanToNodes", "%s:%s-%s" % (s["artifactId"], s.get("start"), s.get("end")), nid)
    for a, b, kind, _cert, via in edges:
        if kind in ("data", "connect", "control"):
            add("signalToDrivers", b, via)
            add("signalToLoads", a, via)
    return {k: {key: sorted(v) for key, v in sorted(d.items())} for k, d in idx.items()}


# ---- orchestration ---------------------------------------------------------
def _worst(a, b):
    return a if QUALITY_RANK[a] >= QUALITY_RANK[b] else b


def _reverse_closure(nodes, seeds):
    referrers = {}
    for nid, n in nodes.items():
        for _, ref in _refs(n):
            referrers.setdefault(ref, set()).add(nid)
    seen, todo = set(seeds), list(seeds)
    while todo:
        for r in referrers.get(todo.pop(), ()):
            if r not in seen:
                seen.add(r)
                todo.append(r)
    return seen


def _analyse(raw, snapshot_id, profile_id, artifacts, cache=None, dirty=None):
    """Run every stage; ids outside `dirty` reuse cached per-node results."""
    cache = cache or {}

    def reusable(nid, kind):
        return dirty is not None and nid not in dirty and nid in cache.get(kind, {})
    def key_of(entry):
        nid = entry.get("id") if isinstance(entry, dict) else None
        return nid if isinstance(nid, str) else None
    counts = {}
    for entry in raw:
        counts[key_of(entry)] = counts.get(key_of(entry), 0) + 1
    quarantined, quarantined_entries, valid, format_new = {}, {}, {}, {}
    for entry in raw:
        nid = key_of(entry)
        errors = (cache["format"][nid] if reusable(nid, "format")
                  else check_format(entry, snapshot_id, profile_id))
        format_new[nid] = errors
        if counts[nid] > 1:
            errors = errors + ["duplicate id"]
        if errors:
            quarantined[str(nid)] = errors
            quarantined_entries[str(nid)] = entry
        else:
            valid[nid] = entry
    for nid in hierarchy_cycles(valid):
        quarantined[nid] = ["hierarchy cycle"]
        quarantined_entries[nid] = valid[nid]
    for nid in quarantined:
        valid.pop(nid, None)
    diags = {nid: (cache["checks"][nid] if reusable(nid, "checks") else check_node(valid[nid], valid, artifacts))
             for nid in sorted(valid)}
    edges, opaque = build_dependencies(valid)
    sccs = find_sccs(edges)

    out, nodes_out = [], {}
    for qid, errors in sorted(quarantined.items()):
        code = "IR-HIER-CYCLE" if errors == ["hierarchy cycle"] else "IR-FORMAT"
        out.append({"id": "%s:%s:0" % (code, qid), "code": code, "severity": "error", "nodeId": qid,
                    "message": "; ".join(errors)})
    for nid in sorted(valid):
        quality = valid[nid]["quality"]
        if valid[nid]["kind"] == "Instance" and valid[nid].get("definitionRef") is None:
            quality = _worst(quality, "unresolved")
        for i, d in enumerate(diags[nid]):
            if d.quality:
                quality = _worst(quality, d.quality)
            out.append({"id": "%s:%s:%d" % (d.code, nid, i), "code": d.code, "severity": d.severity,
                        "nodeId": nid, "message": d.message})
        if nid in opaque:
            quality = _worst(quality, "partial")
            out.append({"id": "IR-DEP-OPAQUE:%s:0" % nid, "code": "IR-DEP-OPAQUE", "severity": "warning",
                        "nodeId": nid, "message": "read set of exprRef, guardRefs or eventRefs is not determinable; left unknown"})
        nodes_out[nid] = dict(valid[nid], quality=quality)
    for scc in sccs:
        out.append({"id": "IR-DEP-CYCLE:%s:0" % scc[0], "code": "IR-DEP-CYCLE", "severity": "info",
                    "nodeId": scc[0], "message": "dependency cycle kept as SCC: " + ", ".join(scc),
                    "affectedScope": scc})
    for nid, node in nodes_out.items():
        if valid[nid].get("diagnosticRefs"):
            node["quality"] = _worst(node["quality"], "unresolved")
            out.append({"id": "IR-DIAGREF:%s:0" % nid, "code": "IR-DIAGREF", "severity": "error", "nodeId": nid,
                        "message": "input diagnosticRefs do not name diagnostics of this snapshot"})
    by_node = {}
    for d in out:
        if d["severity"] != "info":
            by_node.setdefault(d["nodeId"], []).append(d["id"])
    for nid, node in nodes_out.items():
        if node["quality"] != "complete" and nid not in by_node:
            out.append({"id": "IR-QUALITY:%s:0" % nid, "code": "IR-QUALITY", "severity": "warning", "nodeId": nid,
                        "message": "quality %s has no specific diagnostic" % node["quality"]})
            by_node[nid] = ["IR-QUALITY:%s:0" % nid]
        node["diagnosticRefs"] = by_node.get(nid, []) if node["quality"] != "complete" else []
    scope_cache = {}
    for d in out:
        if "affectedScope" not in d:
            nid = d["nodeId"]
            if nid in valid:
                d["affectedScope"] = scope_cache.setdefault(nid, _valid_scope(valid, nid, edges))
            else:
                d["affectedScope"] = scope_cache.setdefault(
                    nid, _quarantine_scope(quarantined_entries.get(nid), nid, valid, edges))
    out.sort(key=lambda d: d["id"])
    degraded = [d for d in out if d["severity"] != "info"]
    scope = sorted({x for d in degraded for x in d["affectedScope"]} |
                   {nid for nid, n in nodes_out.items() if n["quality"] != "complete"})
    body = {"snapshotId": snapshot_id, "profileId": profile_id,
            "quality": "complete" if not scope and not degraded else "partial",
            "affectedScope": scope, "nodes": nodes_out,
            "quarantined": {k: list(v) for k, v in sorted(quarantined.items())},
            "diagnostics": out, "dependencies": [list(e) for e in edges], "dependencyCycles": sccs,
            "generatedNodes": sorted(n for n, v in nodes_out.items()
                                     if _is_generated(v) and not _spans_of(v)),
            "indexes": build_indexes(nodes_out, edges)}
    return body, {"format": format_new, "checks": diags}


def canonical_digest(body):
    return sha256(json.dumps(_plain(body), sort_keys=True).encode("utf8")).hexdigest()


class Snapshot:
    """Read-only published result; private caches only serve incremental update."""

    def __init__(self, body, raw, artifacts, cache):
        self.data = _ro(body)
        self._raw, self._artifacts, self._cache = raw, artifacts, cache

    def __getitem__(self, key):
        return self.data[key]

    @property
    def digest(self):
        return canonical_digest(self.data)


def build_snapshot(nodes, snapshot_id, profile_id, artifacts=None):
    raw, artifacts = copy.deepcopy(list(nodes)), copy.deepcopy(artifacts or {})
    body, cache = _analyse(raw, snapshot_id, profile_id, artifacts)
    return Snapshot(body, raw, artifacts, cache)


def update_snapshot(old, upsert=(), remove=(), verify=True):
    """Re-analyse the dependency closure of changed ids; verify against a full analysis."""
    upsert = copy.deepcopy(list(upsert))
    remove = list(remove)
    if not all(_is_id(nid) for nid in remove):
        raise IRError("IR-ID", "removed nodes must have valid IDs")
    remove = set(remove)
    changed = {n["id"] for n in upsert if isinstance(n, dict) and _is_id(n.get("id"))} | remove
    raw = [n for n in old._raw if not isinstance(n, dict) or not isinstance(n.get("id"), str)
           or n["id"] not in changed] + upsert
    both = {n["id"]: n for n in old._raw + raw if isinstance(n, dict) and isinstance(n.get("id"), str)
            and not isinstance(n.get("kind"), type(None))}
    dirty = _reverse_closure({k: v for k, v in both.items() if isinstance(v.get("kind"), str) and v["kind"] in KINDS}, changed)
    body, cache = _analyse(raw, old["snapshotId"], old["profileId"], old._artifacts, old._cache, dirty)
    new = Snapshot(body, raw, old._artifacts, cache)
    if verify and build_snapshot(raw, old["snapshotId"], old["profileId"], old._artifacts).digest != new.digest:
        raise AssertionError("incremental result differs from full re-analysis")
    return new


class SnapshotStore:
    """Atomic publication: readers see the previous or the next complete snapshot only."""

    def __init__(self):
        self._lock, self._current = threading.Lock(), None

    def current(self):
        return self._current

    def publish(self, build):
        result = build()  # a failing build leaves the published snapshot untouched
        with self._lock:
            self._current = result
        return result


def check_hierarchy(parents):
    """parents: {id: parent id or None}. Raises ValueError on a parent cycle; returns None otherwise."""
    for start in parents:
        seen, cur = set(), start
        while cur is not None and cur in parents:
            if cur in seen:
                raise ValueError("hierarchy cycle through %s" % cur)
            seen.add(cur)
            cur = parents[cur]
    return None


def signal_sccs(edges):
    return find_sccs(edges)


def _analyse_file(text):
    return {"digest": sha256(text.encode("utf8")).hexdigest()}


def analyze(spec):
    return {"files": {name: _analyse_file(text) for name, text in sorted(spec["files"].items())}}


def analyze_incremental(previous, spec, force_wrong=False):
    """Re-analyse only files whose text changed; force_wrong keeps the stale result (negative control)."""
    if force_wrong:
        return copy.deepcopy(previous)
    old = {name: entry["digest"] for name, entry in previous["files"].items()}
    files = {}
    for name, text in sorted(spec["files"].items()):
        digest = sha256(text.encode("utf8")).hexdigest()
        files[name] = previous["files"][name] if old.get(name) == digest else _analyse_file(text)
    return {"files": copy.deepcopy(files)}


_publication_lock = threading.Lock()


def publish_snapshot(path, data, fail=False, cancel_event=None):
    """Write data to path via a temp file and os.replace.

    Failed, cancelled or unserializable publications report their status and leave the existing file untouched.
    """
    path = Path(path)
    try:
        text = json.dumps(_plain(data.data if isinstance(data, Snapshot) else data), sort_keys=True)
    except (TypeError, ValueError) as exc:
        return {"status": "unsupported", "reason": str(exc)}
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as f:
            tmp = Path(f.name)
            f.write(text)
        if fail:
            raise OSError("publication failed before replace")
        if cancel_event is not None and cancel_event.is_set():
            return {"status": "cancelled", "reason": "publication cancelled before replace"}
        with _publication_lock:
            if cancel_event is not None and cancel_event.is_set():
                return {"status": "cancelled", "reason": "publication cancelled before replace"}
            os.replace(tmp, path)
    except OSError as exc:
        return {"status": "failed", "reason": str(exc)}
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return {"status": "published"}


def record_run(oracle, executed, command=None, result=None):
    """Record an explicit outcome; free-form output alone cannot establish a pass."""
    if not executed:
        verdict = "not-run"
    elif _nonempty(oracle) and _nonempty(command):
        status = result.get('status') if isinstance(result, dict) else result
        exit_code = result.get('exitCode') if isinstance(result, dict) else None
        if status in ('fail', 'failed', 'error') or (type(exit_code) is int and exit_code != 0):
            verdict = 'fail'
        elif status in ('pass', 'passed', 'ok'):
            verdict = 'pass'
        else:
            verdict = 'incomplete'
    else:
        verdict = "incomplete"
    return {"verdict": verdict, "oracle": oracle, "command": command, "result": result, "executed": bool(executed)}


def save_run(record, path):
    """Persist a run record (oracle, reproduction command, evidence) with the same atomic publication as snapshots."""
    return publish_snapshot(path, record)


def load_run(path):
    return json.loads(Path(path).read_text(encoding="utf8"))
