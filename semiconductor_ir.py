"""半導体共通IR 8.1(レイヤと所有権 IRStore) と 8.2(共通レコード検証) の候補。MVP schema v1とは分離。"""
import json
from pathlib import Path

from jsonschema import Draft202012Validator


LAYERS = ("intent", "syntax", "elaborated", "evidence")
ANALYSIS_LAYERS = ("syntax", "elaborated", "evidence")
QUALITIES = ("complete", "partial", "unsupported", "unresolved")
APPROVAL_FIELDS = ("approved", "approval", "approvedBy", "approvalState", "reviewId", "lifecycle", "reviewStatus")
MAPPING_BASES = ("structural", "name", "trace")
FUNCTIONAL_STATES = ("unknown", "unverified")


class IRError(ValueError):
    pass


def _text(node, key):
    v = node.get(key)
    if not isinstance(v, str) or not v:
        raise IRError(f"{key} は必須の非空文字列")
    return v


def validate_node(node):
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
        validate_node(node)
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

SCHEMA = json.loads((Path(__file__).parent / "schemas" / "semiconductor-ir-candidate.schema.json").read_text(encoding="utf8"))
_VALIDATOR = Draft202012Validator(SCHEMA)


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
        if span["start"] >= span["end"]:
            problems.append(("IR-SPAN", "span start must be below exclusive end"))
    if not origin["sourceSpans"] and "generatedReason" not in origin:
        problems.append(("IR-SPAN", "a record without sourceSpans needs origin.generatedReason"))
    if record["quality"] != "complete" and not record["diagnosticRefs"]:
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
