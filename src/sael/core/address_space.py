"""Address-space analysis rules (docs/50 9.2). Pure Core logic; the UI must not re-implement it.

Verdicts: "ok", "violation", "unknown". Insufficient evidence is always "unknown".
All arithmetic uses Python's arbitrary-precision ints.
Intervals are half-open; missing evidence yields "unknown" instead of an assumed value.
"""

UNKNOWN = "unknown"
OK = "ok"
VIOLATION = "violation"
_OPS = ("read", "write", "execute")


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def fits_address_width(end, bits):
    """Check a positive exclusive endpoint without allocating 2**bits."""
    return end > 0 and (end - 1).bit_length() <= bits


def _unit_bytes(space):
    unit = space.get("unit")
    if unit == "byte":
        return 1
    if unit == "word":
        wb = space.get("wordBytes")
        return wb if _is_int(wb) and wb > 0 else None
    return None


def normalize_region(space, region):
    """Return {status, start, end, reasons}; start/end are byte offsets, end exclusive."""
    rid = region.get("id")
    scale = _unit_bytes(space)
    bits = space.get("addressBits")
    base, size = region.get("base"), region.get("size")
    if scale is None or not _is_int(bits) or bits <= 0:
        return {"id": rid, "status": UNKNOWN, "reasons": ["address unit/bits undefined"]}
    if not _is_int(base) or not _is_int(size):
        return {"id": rid, "status": UNKNOWN, "reasons": ["base/size undefined"]}
    reasons = []
    if base < 0:
        reasons.append("base negative")
    if size <= 0:
        reasons.append("size must be > 0")
    if base + size > 0 and not fits_address_width(base + size, bits):
        reasons.append("end exceeds 2^addressBits")
    if reasons:
        return {"id": rid, "status": VIOLATION, "reasons": reasons}
    return {"id": rid, "status": OK, "start": base * scale, "end": (base + size) * scale,
            "reasons": []}


def ranges_overlap(a_start, a_end, b_start, b_end):
    return max(a_start, b_start) < min(a_end, b_end)


def classify_overlap(a, b, translations=None):
    """Classify two overlapping regions: explicit_alias / unintended_overlap / unknown / conflict."""
    if a.get("aliasRef") != b.get("id") and b.get("aliasRef") != a.get("id"):
        return {"class": "unintended_overlap", "reasons": []}
    reasons = []
    owner = a if a.get("aliasRef") == b.get("id") else b
    if not owner.get("anchor"):
        reasons.append("alias evidence (anchor) missing")
    tr = (translations or {}).get(owner.get("translationRef"))
    if tr is None or not tr.get("kind"):
        reasons.append("alias/remap mode missing")
    pa, pb = a.get("priority"), b.get("priority")
    if not _is_int(pa) or not _is_int(pb):
        reasons.append("decode priority missing")
    if reasons:
        return {"class": UNKNOWN, "reasons": reasons}
    if pa == pb:
        return {"class": "conflict", "reasons": ["decode priority tie"]}
    return {"class": "explicit_alias", "reasons": []}


def find_overlaps(space, regions, translations=None):
    """Pairwise overlap report. Invalid/unknown regions are reported, not silently skipped."""
    norm = [(r, normalize_region(space, r)) for r in regions]
    issues = [n for _, n in norm if n["status"] != OK]
    good = sorted(((n["start"], n["end"], r) for r, n in norm if n["status"] == OK),
                  key=lambda t: (t[0], t[1]))
    overlaps = []
    for i, (s1, e1, r1) in enumerate(good):
        for s2, e2, r2 in good[i + 1:]:
            if s2 >= e1:
                break
            if ranges_overlap(s1, e1, s2, e2):
                c = classify_overlap(r1, r2, translations)
                overlaps.append({"a": r1.get("id"), "b": r2.get("id"),
                                 "start": max(s1, s2), "end": min(e1, e2), **c})
    if any(n["status"] == VIOLATION for n in issues):
        status = VIOLATION
    elif issues:
        status = UNKNOWN
    else:
        status = OK
    if status != VIOLATION:
        for o in overlaps:
            if o["class"] in ("unintended_overlap", "conflict"):
                status = VIOLATION
                break
            if o["class"] == UNKNOWN:
                status = UNKNOWN
    return {"status": status, "overlaps": overlaps, "regionIssues": issues}


def _byte_span(space, access):
    """Return (start, end, reasons). Only single/incr bursts have a defined address sequence."""
    scale = _unit_bytes(space)
    addr, length = access.get("address"), access.get("lengthBytes")
    if scale is None or not _is_int(addr) or not _is_int(length) or length <= 0 or addr < 0:
        return None, None, ["access address/length undefined or invalid"]
    if access.get("burstKind") not in (None, "single", "incr"):
        return None, None, ["burst address sequence not defined for burstKind"]
    return addr * scale, addr * scale + length, []


def _error_spec(space, kind):
    spec = (space.get("errorSpec") or {}).get(kind) or {}
    return {"response": spec.get("response", UNKNOWN), "sideEffect": spec.get("sideEffect", UNKNOWN)}


def _check_region_access(space, regions, access):
    """Check every byte of the access (via exact elementary segments). Response and side effect
    are reported separately per error kind, taken from space['errorSpec'] only."""
    start, end, why = _byte_span(space, access)
    if why:
        return {"status": UNKNOWN, "reasons": why, "events": []}
    bits = space.get("addressBits")
    if not _is_int(bits) or bits <= 0:
        return {"status": UNKNOWN, "reasons": ["addressBits undefined"], "events": []}
    if not fits_address_width((end - 1) // _unit_bytes(space) + 1, bits):
        return {"status": VIOLATION, "reasons": ["access exceeds address space (overflow)"],
                "events": []}
    norm = [(r, normalize_region(space, r)) for r in regions]
    if any(n["status"] == UNKNOWN for _, n in norm):
        return {"status": UNKNOWN, "reasons": ["region definition unknown"], "events": []}
    valid = [(n["start"], n["end"], r) for r, n in norm if n["status"] == OK]
    cuts = {start, end}
    for s, e, _ in valid:
        cuts.update(p for p in (s, e) if start < p < end)
    cuts = sorted(cuts)
    op = access.get("operation")
    hit_ids, miss, denied, unknown = [], False, False, []
    if op not in _OPS:
        unknown.append("operation undefined")
    for lo in cuts[:-1]:
        cands = [r for s, e, r in valid if s <= lo < e]
        if len(cands) > 1:
            prios = [r.get("priority") for r in cands]
            if not all(_is_int(p) for p in prios) or len(set(prios)) != len(prios):
                unknown.append("overlapping regions without decisive decode priority at %#x" % lo)
                continue
            cands = [max(cands, key=lambda r: r["priority"])]
        if not cands:
            miss = True
            continue
        r = cands[0]
        if r.get("decodeCondition") is not None:
            unknown.append("decodeCondition of %s not evaluated" % r.get("id"))
        if r.get("id") not in hit_ids:
            hit_ids.append(r.get("id"))
        perm = (r.get("permissions") or {}).get(op) if op in _OPS else None
        if perm is None:
            unknown.append("permission for %s on %s undefined" % (op, r.get("id")))
        elif perm is False:
            denied = True
    events = []
    if miss:
        events.append({"kind": "decodeMiss", **_error_spec(space, "decodeMiss")})
    if denied:
        events.append({"kind": "permission", "regions": hit_ids, **_error_spec(space, "permission")})
    if len(hit_ids) > 1 or (miss and hit_ids):
        events.append({"kind": "crossing", "regions": hit_ids, **_error_spec(space, "crossing")})
    if events:
        status = VIOLATION
    elif unknown:
        status = UNKNOWN
    else:
        status = OK
    return {"status": status, "reasons": sorted(set(unknown)), "regions": hit_ids,
            "events": events, "byteRange": [start, end]}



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


def _region(raw, bits, scale):
    base, size = _int(raw.get("base")), _int(raw.get("size"))
    out = {"id": raw.get("id"), "base": base, "size": size, "end": None,
           "priority": raw.get("priority"), "aliasRef": raw.get("aliasRef"),
           "permissions": raw.get("permissions"),
           "decodeCondition": raw.get("decodeCondition"),
           "decodeAnchor": raw.get("decodeAnchor"),
           "errorSpecAnchor": raw.get("errorSpecAnchor"), "status": "ok", "reason": None}
    if base is None or size is None:
        out.update(status=UNKNOWN, reason="base/size missing or not an integer")
    elif base < 0 or size <= 0:
        out.update(status="invalid", reason="base<0 or size<=0")
    else:
        out["base"], out["size"] = base * scale, size * scale
        out["end"] = (base + size) * scale
        if not fits_address_width(base + size, bits):
            out.update(status="invalid", reason="end exceeds 2^addressBits")
    return out


def _evidence(region):
    return {"decodeAnchor": region["decodeAnchor"], "errorSpecAnchor": region["errorSpecAnchor"]}


def _unknown_space(snapshot, profile, reason):
    return {"snapshot": snapshot, "profile": profile, "status": UNKNOWN,
            "reason": reason, "regions": [], "overlaps": []}


def analyze_space(space, snapshot=None, profile=None):
    scale = _unit_bytes(space)
    if scale is None:
        return _unknown_space(snapshot, profile, "address unit or word width is unknown")
    bits = _int(space.get("addressBits"))
    if bits is None or bits <= 0:
        return _unknown_space(snapshot, profile, "addressBits missing")
    regions = [_region(r, bits, scale) for r in space.get("regions", [])]
    ids = [r["id"] for r in regions]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        return _unknown_space(snapshot, profile, "region ids must be non-empty and unique")
    valid = [r for r in regions if r["status"] == "ok"]
    raw = {r.get("id"): r for r in space.get("regions", [])}
    trs = space.get("translations") or {}
    if isinstance(trs, list):
        trs = {t.get("id"): t for t in trs if isinstance(t, dict)}
    overlaps = []
    for i, a in enumerate(valid):
        for b in valid[i + 1:]:
            if max(a["base"], b["base"]) >= min(a["end"], b["end"]):
                continue
            explicit = a["aliasRef"] == b["id"] or b["aliasRef"] == a["id"]
            kind = "alias" if explicit else "overlap"
            verdict = classify_overlap(raw[a["id"]], raw[b["id"]], trs)
            if not _is_int(a["priority"]) or not _is_int(b["priority"]) or a["priority"] == b["priority"]:
                winner = UNKNOWN
            else:
                winner = a["id"] if a["priority"] > b["priority"] else b["id"]
            overlaps.append({"regions": [a["id"], b["id"]], "kind": kind,
                             "aliasVerdict": verdict["class"] if explicit else None,
                             "aliasReasons": verdict["reasons"] if explicit else [],
                             "start": max(a["base"], b["base"]),
                             "end": min(a["end"], b["end"]), "decodeWinner": winner,
                             "evidence": [_evidence(a), _evidence(b)]})
    return {"snapshot": snapshot, "profile": profile, "status": "ok", "reason": None,
            "addressBits": bits, "unitBytes": scale, "regions": regions, "overlaps": overlaps}


def _check_analyzed_access(analysis, access):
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
    if access.get("burstKind") not in (None, "single", "incr"):
        res["reason"] = "burst address sequence is not specified"
        return res
    scale = analysis.get("unitBytes", 1)
    addr *= scale
    end = addr + length
    if not fits_address_width((end - 1) // scale + 1, analysis["addressBits"]):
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
    cuts = sorted({addr, end} | {p for r in hits for p in (r["base"], r["end"]) if addr < p < end})
    winners, missing = [], False
    for lo in cuts[:-1]:
        candidates = [r for r in hits if r["base"] <= lo < r["end"]]
        if not candidates:
            missing = True
            continue
        if any(r.get("decodeCondition") not in (None, "always", "address_range") for r in candidates):
            res["reason"] = "decode condition is not evaluated"
            return res
        if len(candidates) > 1:
            priorities = [r["priority"] for r in candidates]
            if not all(_is_int(p) for p in priorities) or len(set(priorities)) != len(priorities):
                res["result"], res["reason"] = "multi_hit", "decode priority is not decisive"
                return res
            candidates = [max(candidates, key=lambda r: r["priority"])]
        if candidates[0] not in winners:
            winners.append(candidates[0])
    if not winners:
        res["result"] = "decode_miss"
    elif missing or len(winners) > 1:
        res["result"] = "crossing"
    elif winners[0]["permissions"] is None:
        res["result"] = "hit"
        res["reason"] = "permissions not specified"
    elif access.get("operation") not in _OPS or (isinstance(winners[0]["permissions"], dict) and
                                                access.get("operation") not in winners[0]["permissions"]):
        res["reason"] = "permissions not specified"
    elif (isinstance(winners[0]["permissions"], dict) and
          winners[0]["permissions"].get(access.get("operation")) is False) or (
          not isinstance(winners[0]["permissions"], dict) and access.get("operation") not in winners[0]["permissions"]):
        res["result"] = "permission_denied"
    else:
        res["result"] = "hit"
    return res


def evaluate_evidence(result, snapshot, profile):
    """Judge a stored result against the current snapshot/profile: current / stale / unknown.
    Never returns a current pass for evidence from a different snapshot or profile."""
    old_s, old_p = result.get("snapshot"), result.get("profile")
    if snapshot is None or profile is None or old_s is None or old_p is None:
        return {"state": UNKNOWN, "reason": "snapshot/profile missing; cannot confirm currency"}
    if old_s != snapshot or old_p != profile:
        changed = [n for n, o, c in (("snapshot", old_s, snapshot), ("profile", old_p, profile)) if o != c]
        return {"state": "stale", "reason": "changed: " + ",".join(changed)}
    return {"state": "current", "reason": None}


def check_access(*args):
    """check_access(space, regions, access) -> verdict with events;
    check_access(analysis, access) -> result for an analyze_space() analysis."""
    if len(args) == 3:
        return _check_region_access(*args)
    if len(args) == 2:
        return _check_analyzed_access(*args)
    raise TypeError("check_access takes (space, regions, access) or (analysis, access)")
