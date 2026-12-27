"""Static bit mapping segments (EXT-114 candidate): validation, small 2-state oracle, composition.

Offsets are packed-value LSB = 0. Segment target offset t+j maps to source s+j
(forward) or s+length-1-j (reverse). A segment with "constant" (0/1) has no source.
"""

FORWARD, REVERSE = "forward", "reverse"


def declared_to_offset(left, right, index):
    if type(left) is not int or type(right) is not int or type(index) is not int:
        return None
    sign = 1 if left >= right else -1
    offset = (index - right) * sign
    return offset if 0 <= offset <= abs(left - right) else None


def segment(source, target, source_lsb, target_lsb, length, order=0,
            direction=FORWARD, constant=None):
    return {"sourceEndpointId": source, "targetEndpointId": target,
            "sourceLsbOffset": source_lsb, "targetLsbOffset": target_lsb,
            "length": length, "order": order, "direction": direction,
            "constant": constant}


def _source_bit(seg, j):
    if seg.get("constant") is not None:
        return None
    base = seg["sourceLsbOffset"]
    return base + (seg["length"] - 1 - j if seg.get("direction") == REVERSE else j)


def check(segments, widths, target_ids=None):
    """Return findings [{kind, certainty, segment, endpoint, detail}]. Never fills holes."""
    from collections import defaultdict
    segments = list(segments)
    findings = []

    def add(kind, certainty, seg, endpoint, detail=""):
        findings.append({"kind": kind, "certainty": certainty, "segment": seg,
                         "endpoint": endpoint, "detail": detail})

    driven, used = defaultdict(list), defaultdict(list)
    for i, seg in enumerate(segments):
        length = seg.get("length")
        if type(length) is not int or length <= 0:
            add("invalid_length", "definite", i, seg.get("targetEndpointId"))
            continue
        if seg.get("direction", FORWARD) not in (FORWARD, REVERSE):
            add("invalid_direction", "definite", i, seg.get("targetEndpointId"))
            continue
        if seg.get("constant") not in (None, 0, 1):
            add("invalid_constant", "definite", i, seg.get("targetEndpointId"))
            continue
        ok = True
        ends = [(seg["targetEndpointId"], seg["targetLsbOffset"])]
        if seg.get("constant") is None:
            ends.append((seg["sourceEndpointId"], seg["sourceLsbOffset"]))
        for endpoint, lsb in ends:
            width = widths.get(endpoint)
            if type(width) is not int or width <= 0:
                add("unknown_width", "unknown", i, endpoint, "width unresolved")
                ok = False
            elif type(lsb) is not int or lsb < 0 or lsb + length > width:
                add("out_of_range", "definite", i, endpoint,
                    "offset %s length %s width %s" % (lsb, length, width))
                ok = False
        if not ok:
            continue
        start = seg["targetLsbOffset"]
        driven[seg["targetEndpointId"]].append((start, start + length, i))
        if seg.get("constant") is None:
            start = seg["sourceLsbOffset"]
            used[seg["sourceEndpointId"]].append((start, start + length, i))

    def gaps(intervals, width, target=None):
        cursor = 0
        missing = []
        for lo, hi, index in sorted(intervals):
            if lo > cursor:
                missing.append((cursor, lo))
            elif lo < cursor and target is not None:
                add("overlapping_target", "definite", index, target, "bit %d" % lo)
            cursor = max(cursor, hi)
        if cursor < width:
            missing.append((cursor, width))
        return missing

    def describe(intervals):
        if sum(hi - lo for lo, hi in intervals) <= 64:
            return str([bit for lo, hi in intervals for bit in range(lo, hi)])
        return str([(lo, hi - 1) for lo, hi in intervals[:64]]) + " (inclusive ranges)"
    targets = (target_ids if target_ids is not None else
               sorted({s["targetEndpointId"] for s in segments}))
    for target in targets:
        width = widths.get(target)
        if type(width) is not int:
            add("unknown_width", "unknown", None, target, "target width unresolved")
            continue
        holes = gaps(driven[target], width, target)
        if holes:
            add("target_hole", "definite", None, target, "bits %s" % describe(holes))
    sources = {s["sourceEndpointId"] for s in segments if s.get("constant") is None}
    for src in sorted(sources):
        width = widths.get(src)
        if type(width) is int:
            dropped = gaps(used[src], width)
            if dropped:
                add("source_unused", "candidate", None, src,
                    "bits %s (truncation if intentional)" % describe(dropped))
    return findings


def expand(segments):
    """Small oracle: {(target, bit): (source, bit) | ('const', value)}."""
    result = {}
    for seg in segments:
        for j in range(seg["length"]):
            if seg.get("constant") is not None:
                value = ("const", seg["constant"])
            else:
                value = (seg["sourceEndpointId"], _source_bit(seg, j))
            result[(seg["targetEndpointId"], seg["targetLsbOffset"] + j)] = value
    return result


def mapping_window(segments, widths, target, first=0, size=64):
    """Inspect a bounded target window without expanding the complete bus."""
    if type(first) is not int or first < 0 or type(size) is not int or not 1 <= size <= 128:
        raise ValueError("invalid mapping window")
    width = widths.get(target)
    if type(width) is not int or width < 1:
        raise ValueError("target width unresolved")
    if first >= width:
        raise ValueError("window outside target")
    findings = check(segments, widths, [target])
    invalid = {f["segment"] for f in findings if f["kind"] in
               ("invalid_length", "invalid_direction", "invalid_constant", "out_of_range", "unknown_width")
               and f["segment"] is not None}
    bits = [{"targetBit": bit, "sources": []} for bit in range(first, min(first + size, width))]
    for i, seg in enumerate(segments):
        if i in invalid or seg["targetEndpointId"] != target:
            continue
        lo = seg["targetLsbOffset"]
        for bit in range(max(first, lo), min(first + size, width, lo + seg["length"])):
            src = ({"constant": seg["constant"]} if seg.get("constant") is not None else
                   {"endpoint": seg["sourceEndpointId"], "bit": _source_bit(seg, bit - lo)})
            bits[bit - first]["sources"].append(dict(segment=i, **src))
    return dict(target=target, width=width, first=first, bits=bits, findings=findings,
                nextFirst=first + size if first + size < width else None)


def apply_bits(segments, target, width, inputs):
    """inputs {endpoint: '1011' (MSB first)}. Returns MSB-first string; undriven bits raise."""
    mapping = expand(segments)
    out = []
    for bit in range(width - 1, -1, -1):
        src = mapping.get((target, bit))
        if src is None:
            raise ValueError("target bit %d undriven" % bit)
        if src[0] == "const":
            out.append(str(src[1]))
        else:
            text = inputs[src[0]]
            out.append(text[len(text) - 1 - src[1]])
    return "".join(out)


def compose(first, second):
    """Chain first (A->M) with second (M->B) by interval intersection on M.

    One-to-many is preserved as multiple segments; constants stay constants.
    """
    result = []
    for b in second:
        if b.get("constant") is not None:
            result.append(dict(b))
            continue
        b_lo = b["sourceLsbOffset"]
        b_hi = b_lo + b["length"] - 1
        b_rev = b.get("direction") == REVERSE
        for a in first:
            if a["targetEndpointId"] != b["sourceEndpointId"]:
                continue
            lo = max(b_lo, a["targetLsbOffset"])
            hi = min(b_hi, a["targetLsbOffset"] + a["length"] - 1)
            if lo > hi:
                continue
            n = hi - lo + 1
            t_lsb = b["targetLsbOffset"] + (b_hi - hi if b_rev else lo - b_lo)
            order = max(a["order"], b["order"])
            if a.get("constant") is not None:
                result.append(segment(None, b["targetEndpointId"], 0, t_lsb, n,
                                      order, FORWARD, a["constant"]))
                continue
            a_rev = a.get("direction") == REVERSE

            def a_src(m):
                j = m - a["targetLsbOffset"]
                return a["sourceLsbOffset"] + (a["length"] - 1 - j if a_rev else j)

            # target ascending follows M descending when b is reversed
            s0, s1 = a_src(hi if b_rev else lo), a_src(lo if b_rev else hi)
            direction = FORWARD if s1 >= s0 else REVERSE
            result.append(segment(a["sourceEndpointId"], b["targetEndpointId"],
                                  min(s0, s1), t_lsb, n, order, direction))
    return result
