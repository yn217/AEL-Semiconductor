"""Candidate semiconductor IR: layers/ownership IRStore (docs/89 8.1), common record checks (8.2) and node-type contract (8.3).

Pure data checks. Nothing here parses RTL, evaluates expressions or approves records.
Separate from the MVP schema v1.
"""
import json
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

# kind -> (required fields, fields that hold references to other nodes)
SPECS = {
    "DesignUnit": (("name", "unitKind", "declarationRefs", "parameterRefs", "portRefs"), ("portRefs", "parameterRefs")),
    "Instance": (("pathSegments", "parentRef", "parameterBindings"), ("parentRef", "definitionRef")),
    "Port": (("ownerRef", "name", "direction", "typeRef", "domainRefs"), ("ownerRef", "typeRef", "domainRefs")),
    "Signal": (("ownerRef", "name", "typeRef", "storageKind"), ("ownerRef", "typeRef")),
    "Type": (("typeKind", "widthState", "signedness", "logicStates", "dimensions"), ()),
    "Endpoint": (("instanceRef", "portOrSignalRef", "selection"), ("instanceRef", "portOrSignalRef")),
    "Connection": (("sourceEndpoints", "targetEndpoints", "bitMapping", "conversion", "sourceSpans"),
                   ("sourceEndpoints", "targetEndpoints")),
    "Process": (("ownerRef", "processKind", "eventRefs", "assignmentRefs"), ("ownerRef", "assignmentRefs")),
    "Assignment": (("targetRef", "exprRef", "guardRefs", "updatePhase", "processRef"), ("targetRef", "processRef")),
    "Domain": (("domainKind", "signalRef", "edge", "relationRefs"), ("signalRef", "relationRefs")),
    "Operation": (("phaseRefs", "resourceRefs", "guardRefs", "effectRefs"), ("resourceRefs",)),
    "Resource": (("ownerRef", "resourceKind", "identityKeys"), ("ownerRef",)),
    "Dependency": (("fromRef", "toRef", "kind", "certainty", "guardRefs"), ("fromRef", "toRef")),
}
OPTIONAL = {
    "Instance": ("definitionRef", "unresolvedReason"),
    "Type": ("width", "widthReason"),
    "Port": ("unsupportedReason",),
}
# Dependency uses "kind" for the node kind; its dependency kind is carried in "dependencyKind".
SPECS["Dependency"] = (("fromRef", "toRef", "dependencyKind", "certainty", "guardRefs"), ("fromRef", "toRef"))


def _is_id(value):
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def _is_int(value):
    return type(value) is int


def _nonempty(value):
    return isinstance(value, str) and value.strip() != ""


def _id_list(value):
    return isinstance(value, list) and all(_is_id(v) for v in value)


def _type_errors(node, err):
    if node["typeKind"] not in TYPE_KINDS:
        err("typeKind", "unknown typeKind %r" % (node["typeKind"],))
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


def _selection_errors(sel, err):
    kind = sel.get("selectionKind") if isinstance(sel, dict) else None
    if kind not in ENUMS["selectionKind"]:
        err("selection", "selectionKind must be one of %s" % ", ".join(ENUMS["selectionKind"]))
        return
    expected = {"whole": set(), "packed_slice": {"left", "right"}, "unpacked_index": {"index"},
                "dynamic": {"certainty", "rangeLeft", "rangeRight"}}[kind]
    if set(sel) - {"selectionKind"} != expected:
        err("selection", "%s selection needs exactly %s" % (kind, sorted(expected) or "no extra fields"))
        return
    for field in ("left", "right", "index", "rangeLeft", "rangeRight"):
        if field in sel and not _is_int(sel[field]):
            err("selection." + field, "must be an integer")
    if kind == "dynamic" and sel["certainty"] not in ("conservative", "unknown"):
        err("selection.certainty", "dynamic select must be conservative or unknown")


def _connection_errors(node, err):
    for field in ("sourceEndpoints", "targetEndpoints"):
        if not _id_list(node[field]) or not node[field]:
            err(field, "must be a non-empty list of IDs")
    conv = node["conversion"]
    if not isinstance(conv, dict) or set(conv) != {"kind", "sourceWidth", "targetWidth"} \
            or conv["kind"] not in ENUMS["conversion"]:
        err("conversion", "needs kind, sourceWidth and targetWidth")
    else:
        for field in ("sourceWidth", "targetWidth"):
            v = conv[field]
            if v is not None and not (isinstance(v, str) and WIDTH_PATTERN.fullmatch(v)):
                err("conversion." + field, "must be a positive decimal string or null (unknown)")
    if not isinstance(node["bitMapping"], list):
        err("bitMapping", "must be a list of segments")
    else:
        keys = {"sourceEndpointId", "targetEndpointId", "sourceLsbOffset", "targetLsbOffset", "length", "order"}
        for i, seg in enumerate(node["bitMapping"]):
            p = "bitMapping[%d]" % i
            if not isinstance(seg, dict) or set(seg) != keys:
                err(p, "segment needs exactly %s" % sorted(keys))
                continue
            if not _is_id(seg["sourceEndpointId"]) or not _is_id(seg["targetEndpointId"]):
                err(p, "endpoint IDs must be IDs")
            for f in ("sourceLsbOffset", "targetLsbOffset"):
                if not _is_int(seg[f]) or seg[f] < 0:
                    err(p + "." + f, "must be a non-negative integer")
            if not _is_int(seg["length"]) or seg["length"] < 1:
                err(p + ".length", "must be a positive integer (length 0 is an error)")
            if seg["order"] not in ENUMS["order"]:
                err(p + ".order", "must be forward or reverse")
    if not isinstance(node["sourceSpans"], list):
        err("sourceSpans", "must be a list")


def _origin_errors(node, err):
    origin = node.get("origin")
    keys = {"adapter", "version", "inputDigest", "sourceSpans", "reason"}
    if not isinstance(origin, dict) or not keys >= set(origin) or not {"adapter", "version", "inputDigest", "sourceSpans"} <= set(origin):
        err("origin", "needs adapter, version, inputDigest, sourceSpans (reason optional)")
        return
    for f in ("adapter", "version", "inputDigest"):
        if not _nonempty(origin[f]):
            err("origin." + f, "must be a non-empty string")
    if not isinstance(origin["sourceSpans"], list):
        err("origin.sourceSpans", "must be a list")
    elif not origin["sourceSpans"] and not _nonempty(origin.get("reason")):
        err("origin.reason", "a node without source spans must state why it was generated")


def validate_node(node):
    """Return a list of (path, message); empty means the node is well formed."""
    errors = []

    def err(path, message):
        errors.append((path, message))

    if not isinstance(node, dict):
        return [("", "node must be an object")]
    kind = node.get("kind")
    if kind not in SPECS:
        return [("kind", "unknown node kind %r" % (kind,))]
    required, _ = SPECS[kind]
    allowed = set(COMMON) | set(required) | set(OPTIONAL.get(kind, ()))
    for field in sorted(set(node) - allowed):
        err(field, "unknown field (parser output never carries approval flags)")
    for field in COMMON + required:
        if field not in node and not (field in ("snapshotId", "profileId") and node.get("layer") == "intent")                 and field != "diagnosticRefs":
            err(field, "required field is missing")
    if errors:
        return errors
    if not _is_id(node["id"]):
        err("id", "invalid ID")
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
            ok = _id_list(value) if isinstance(value, list) else (_is_id(value) or (value is None and field in ("parentRef", "instanceRef")))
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
        if not isinstance(node["declarationRefs"], list):
            err("declarationRefs", "must be a list")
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
    elif kind == "Process":
        if node["processKind"] not in ENUMS["processKind"]:
            err("processKind", "must be one of %s" % ", ".join(ENUMS["processKind"]))
    elif kind == "Assignment":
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


def validate_graph(nodes):
    """Check each node, then references, snapshot/profile consistency and instance parent cycles.

    Returns {"valid": [ids], "isolated": {id: [(path, message)]}}. Invalid nodes are isolated,
    never repaired. Dependency and connection cycles are legal and are not checked.
    """
    isolated, by_id = {}, {}
    for index, node in enumerate(nodes):
        errors = validate_node(node)
        key = node.get("id") if isinstance(node, dict) and _is_id(node.get("id")) else "#%d" % index
        if key in by_id or key in isolated:
            errors = errors + [("id", "duplicate ID")]
        if errors:
            isolated.setdefault(key, []).extend(errors)
        else:
            by_id[key] = node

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

    for key, node in list(by_id.items()):
        problems = []
        for field, ref in refs_of(node):
            target = by_id.get(ref)
            if target is None:
                problems.append((field, "reference %s does not resolve to a valid node" % ref))
            elif target["layer"] != "intent" and node["layer"] != "intent" and \
                    (target["snapshotId"], target["profileId"]) != (node["snapshotId"], node["profileId"]):
                problems.append((field, "reference %s crosses snapshot/profile" % ref))
        if problems:
            isolated.setdefault(key, []).extend(problems)

    for key, node in by_id.items():
        if node["kind"] != "Instance" or key in isolated:
            continue
        seen, current = {key}, node
        while current is not None and current["kind"] == "Instance" and current["parentRef"] is not None:
            parent = by_id.get(current["parentRef"])
            if parent is None:
                break
            if parent["id"] in seen:
                isolated.setdefault(key, []).append(("parentRef", "instance hierarchy cycle"))
                break
            seen.add(parent["id"])
            current = parent
    valid = [k for k in by_id if k not in isolated]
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
                                      "type": "object", "required": ["artifactId"], "additionalProperties": False,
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
    branches = []
    for kind, (required, _) in sorted(SPECS.items()):
        kind_props = {"kind": {"const": kind}}
        for field in required:
            if field in enum_fields:
                kind_props[field] = {"enum": list(ENUMS[enum_fields[field]])}
        if kind == "Type":
            kind_props["typeKind"] = {"enum": list(TYPE_KINDS)}
            kind_props["width"] = {"type": ["string", "null"], "pattern": "^[1-9][0-9]*$"}
        branches.append({"if": {"properties": {"kind": {"const": kind}}},
                         "then": {"required": list(required), "properties": kind_props}})
    ref = {"type": "object", "required": ["layer", "id"], "additionalProperties": False,
           "properties": {"layer": {"enum": list(LAYERS)}, "id": {"type": "string", "minLength": 1}}}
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
    _text(node, "kind")
    layer = node.get("layer")
    if layer not in LAYERS:
        raise IRError(f"layer 不正: {layer!r}")
    if node.get("quality", "complete") not in QUALITIES:
        raise IRError("quality 不正")
    if layer in ANALYSIS_LAYERS:
        _text(node, "snapshotId")
        _text(node, "profileId")
        origin = node.get("origin")
        if not isinstance(origin, dict):
            raise IRError("解析レイヤは origin が必須")
        for k in ("adapter", "inputDigest"):
            _text(origin, k)
        for f in APPROVAL_FIELDS:
            if f in node:
                raise IRError("解析出力に承認フラグを付けない")
        if node.get("quality", "complete") != "complete" and not node.get("diagnosticRefs"):
            raise IRError("品質低下には diagnosticRefs が必要")
    return node


class IRStore:
    def __init__(self):
        self._nodes = {}
        self._mappings = {}

    def add(self, node):
        validate_store_node(node)
        key = (node["layer"], node["id"])
        if key in self._nodes:
            raise IRError(f"同一レイヤの同名レコードは上書き不可: {key}")
        self._nodes[key] = dict(node)
        return key

    def get(self, layer, node_id):
        return self._nodes.get((layer, node_id))

    def same_id(self, node_id):
        return {l: self._nodes[(l, node_id)] for l in LAYERS if (l, node_id) in self._nodes}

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
            if not isinstance(r, dict) or (r.get("layer"), r.get("id")) not in self._nodes:
                raise IRError(f"{k} が存在しないノードを指す")
            refs.append(self._nodes[(r["layer"], r["id"])])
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
            _text(mapping, "traceRef")
        fm = mapping.get("functionalMatch", "unknown")
        if fm not in FUNCTIONAL_STATES:
            raise IRError("構造一致を機能一致として確定できない")
        if any(f in mapping for f in APPROVAL_FIELDS):
            raise IRError("MappingCandidate に承認フラグを付けない")
        self._mappings[mid] = dict(mapping, kind="MappingCandidate", functionalMatch=fm)
        return mid

    def mappings_for(self, layer, node_id):
        return [m for m in self._mappings.values()
                if any((m[k]["layer"], m[k]["id"]) == (layer, node_id) for k in ("fromRef", "toRef"))]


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
        problems.extend((rule, "[%d] %s" % (index, message)) for rule, message in validate_record(record))
        if problems and problems[-1][1].startswith("[%d] record must" % index):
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
    if order not in ORDERS:
        raise IRError("order", "order must be forward or reverse")
    seg = {"sourceEndpointId": source, "targetEndpointId": target,
           "sourceLsbOffset": _int(source_lsb, "offset", "sourceLsbOffset"),
           "targetLsbOffset": _int(target_lsb, "offset", "targetLsbOffset"),
           "length": _int(length, "length", "length", 1), "order": order}
    for side, lsb, rng in (("source", source_lsb, source_range), ("target", target_lsb, target_range)):
        if rng is None:
            continue
        if lsb + length > rng["width"]:
            raise IRError("offset", f"{side} segment exceeds declared width {rng['width']}")
        seg[side + "DeclaredRange"] = {"left": offset_to_index(rng, lsb + length - 1),
                                       "right": offset_to_index(rng, lsb)}
    return seg


def validate_bit_mapping(segments):
    """Returns diagnostics; a target bit must not be mapped twice."""
    diags, used = [], {}
    for i, seg in enumerate(segments):
        missing = [k for k in SEGMENT_KEYS if k not in seg]
        if missing:
            diags.append({"rule": "segment", "index": i, "message": "missing " + ",".join(missing)})
            continue
        if seg["order"] not in ORDERS or type(seg["length"]) is not int or seg["length"] < 1:
            diags.append({"rule": "segment", "index": i, "message": "invalid order or length"})
            continue
        for bit in range(seg["targetLsbOffset"], seg["targetLsbOffset"] + seg["length"]):
            key = (seg["targetEndpointId"], bit)
            if key in used:
                diags.append({"rule": "overlap", "index": i, "message": f"target bit {bit} already mapped by segment {used[key]}"})
                break
            used[key] = i
    return diags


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
    if kind not in CONVERSIONS:
        raise IRError("conversion", f"unsupported conversion {kind!r}")
    sw, tw = _width(source_width), _width(target_width)
    for name, raw, w in (("source", source_width, sw), ("target", target_width, tw)):
        if w is None and raw not in (None, "unknown"):
            raise IRError("width", f"{name} width must be a positive integer or unknown")
    if sw and tw:
        if kind in {"sign_extend", "zero_extend"} and tw < sw:
            raise IRError("conversion", f"{kind} cannot narrow {sw} to {tw}")
        if kind == "truncate" and tw > sw:
            raise IRError("conversion", f"truncate cannot widen {sw} to {tw}")
    return {"nodeType": "Conversion", "conversion": kind, "sourceEndpointId": source_endpoint,
            "targetEndpointId": target_endpoint, "sourceWidth": sw or "unknown",
            "targetWidth": tw or "unknown", "widthState": "known" if sw and tw else "unknown"}


def dynamic_select(endpoint, candidate_lo=None, candidate_hi=None, certainty="conservative"):
    if certainty not in CERTAINTIES:
        raise IRError("certainty", "certainty must be conservative or unknown")
    if certainty == "unknown":
        return {"endpointId": endpoint, "candidateRange": None, "certainty": certainty}
    if candidate_lo is None or candidate_hi is None:
        raise IRError("candidate", "conservative select needs a candidate range")
    _int(candidate_lo, "candidate", "candidate_lo")
    _int(candidate_hi, "candidate", "candidate_hi")
    if candidate_lo > candidate_hi:
        raise IRError("candidate", "candidate range is inverted")
    return {"endpointId": endpoint, "candidateRange": {"lsbOffset": candidate_lo, "msbOffset": candidate_hi},
            "certainty": certainty}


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
