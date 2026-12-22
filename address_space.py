"""Address-space analysis rules (docs/50 9.2). Pure Core logic; the UI must not re-implement it.

Verdicts: "ok", "violation", "unknown". Insufficient evidence is always "unknown".
All arithmetic uses Python's arbitrary-precision ints.
"""

UNKNOWN = "unknown"
OK = "ok"
VIOLATION = "violation"
_OPS = ("read", "write", "execute")


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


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
    if base + size > (1 << bits):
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


def check_access(space, regions, access):
    """Check every byte of the access (via exact elementary segments). Response and side effect
    are reported separately per error kind, taken from space['errorSpec'] only."""
    start, end, why = _byte_span(space, access)
    if why:
        return {"status": UNKNOWN, "reasons": why, "events": []}
    bits = space.get("addressBits")
    if not _is_int(bits) or bits <= 0:
        return {"status": UNKNOWN, "reasons": ["addressBits undefined"], "events": []}
    if end > (1 << bits) * _unit_bytes(space):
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
