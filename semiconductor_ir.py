"""Connection and dependency records for the semiconductor IR (docs/89 8.4).

Pure, deterministic helpers. Anything the spec does not define is returned as
"unknown"/"unjudged" rather than guessed.
"""

ORDERS = {"forward", "reverse"}
CONVERSIONS = {"sign_extend", "zero_extend", "truncate", "cast"}
CERTAINTIES = {"conservative", "unknown"}
RESOLVED_NETS = {"tri", "triand", "trior", "wand", "wor", "trireg", "tri0", "tri1", "supply0", "supply1", "uwire"}
SEGMENT_KEYS = ("sourceEndpointId", "targetEndpointId", "sourceLsbOffset", "targetLsbOffset", "length", "order")


class IRError(ValueError):
    def __init__(self, rule, message):
        super().__init__(message)
        self.rule = rule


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
