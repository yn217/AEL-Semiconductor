"""半導体共通IR 8.1: レイヤと所有権（候補。MVP schema v1とは分離）。"""

LAYERS = ("intent", "syntax", "elaborated", "evidence")
ANALYSIS_LAYERS = ("syntax", "elaborated", "evidence")
QUALITIES = ("complete", "partial", "unsupported", "unresolved")
APPROVAL_FIELDS = ("approved", "approval", "approvedBy", "approvalState")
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
