"""Core judgement for address-space regions and accesses (docs/50 9.2).

Intervals are half-open byte ranges; Python integers keep arbitrary precision.
Missing evidence yields "unknown" instead of an assumed value.
"""

UNKNOWN = "unknown"


def _int(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError:
            return None
    return None


def _region(raw, limit):
    base, size = _int(raw.get("base")), _int(raw.get("size"))
    out = {"id": raw.get("id"), "base": base, "size": size, "end": None,
           "priority": raw.get("priority"), "aliasRef": raw.get("aliasRef"),
           "permissions": raw.get("permissions"),
           "decodeAnchor": raw.get("decodeAnchor"),
           "errorSpecAnchor": raw.get("errorSpecAnchor"), "status": "ok", "reason": None}
    if base is None or size is None:
        out.update(status=UNKNOWN, reason="base/size missing or not an integer")
    elif base < 0 or size <= 0:
        out.update(status="invalid", reason="base<0 or size<=0")
    else:
        out["end"] = base + size
        if out["end"] > limit:
            out.update(status="invalid", reason="end exceeds 2^addressBits")
    return out


def _evidence(region):
    return {"decodeAnchor": region["decodeAnchor"], "errorSpecAnchor": region["errorSpecAnchor"]}


def _unknown_space(snapshot, profile, reason):
    return {"snapshot": snapshot, "profile": profile, "status": UNKNOWN,
            "reason": reason, "regions": [], "overlaps": []}


def analyze_space(space, snapshot=None, profile=None):
    if space.get("unit") != "byte":
        return _unknown_space(snapshot, profile, "only byte unit is normalized")
    bits = _int(space.get("addressBits"))
    if bits is None or bits <= 0:
        return _unknown_space(snapshot, profile, "addressBits missing")
    limit = 1 << bits
    regions = [_region(r, limit) for r in space.get("regions", [])]
    valid = [r for r in regions if r["status"] == "ok"]
    overlaps = []
    for i, a in enumerate(valid):
        for b in valid[i + 1:]:
            if max(a["base"], b["base"]) >= min(a["end"], b["end"]):
                continue
            explicit = a["aliasRef"] == b["id"] or b["aliasRef"] == a["id"]
            kind = "alias" if explicit else "overlap"
            if a["priority"] is None or b["priority"] is None or a["priority"] == b["priority"]:
                winner = UNKNOWN
            else:
                winner = a["id"] if a["priority"] > b["priority"] else b["id"]
            overlaps.append({"regions": [a["id"], b["id"]], "kind": kind,
                             "start": max(a["base"], b["base"]),
                             "end": min(a["end"], b["end"]), "decodeWinner": winner,
                             "evidence": [_evidence(a), _evidence(b)]})
    return {"snapshot": snapshot, "profile": profile, "status": "ok", "reason": None,
            "addressBits": bits, "regions": regions, "overlaps": overlaps}


def check_access(analysis, access):
    """Judge every byte of an access against the analyzed regions."""
    res = {"snapshot": analysis.get("snapshot"), "profile": analysis.get("profile"),
           "access": dict(access), "result": UNKNOWN, "reason": None, "regions": [],
           "evidence": []}
    if analysis["status"] != "ok":
        res["reason"] = analysis["reason"]
        return res
    addr, length = _int(access.get("address")), _int(access.get("lengthBytes"))
    if addr is None or length is None or addr < 0 or length <= 0:
        res["result"] = "invalid"
        res["reason"] = "address/lengthBytes must be integer, address>=0, length>0"
        return res
    if access.get("burstKind") not in (None, "single"):
        res["reason"] = "burst address sequence is not specified"
        return res
    end = addr + length
    if end > (1 << analysis["addressBits"]):
        res["result"] = "out_of_space"
        res["reason"] = "access exceeds 2^addressBits"
        return res
    unknown_regions = [r for r in analysis["regions"] if r["status"] == UNKNOWN]
    hits = [r for r in analysis["regions"] if r["status"] == "ok"
            and max(addr, r["base"]) < min(end, r["end"])]
    res["regions"] = [r["id"] for r in hits]
    res["evidence"] = [_evidence(r) for r in hits]
    cursor = addr
    for r in sorted(hits, key=lambda r: r["base"]):
        if r["base"] > cursor:
            break
        cursor = max(cursor, r["end"])
    covered = cursor >= end
    if unknown_regions and not covered:
        res["reason"] = "regions with unknown extent: " + ",".join(str(r["id"]) for r in unknown_regions)
        return res
    single = [r for r in hits if r["base"] <= addr and end <= r["end"]]
    if not hits:
        res["result"] = "decode_miss"
    elif not single:
        res["result"] = "crossing"
    elif len(single) > 1:
        res["result"] = "multi_hit"
    elif single[0]["permissions"] is None:
        res["result"] = "hit"
        res["reason"] = "permissions not specified"
    elif access.get("operation") not in single[0]["permissions"]:
        res["result"] = "permission_denied"
    else:
        res["result"] = "hit"
    return res
