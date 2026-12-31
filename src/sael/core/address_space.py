"""Address-space analysis rules (docs/50 9.2). Pure Core logic; the UI must not re-implement it.

Verdicts: "ok", "violation", "unknown". Insufficient evidence is always "unknown".
All arithmetic uses Python's arbitrary-precision ints.
Intervals are half-open; missing evidence yields "unknown" instead of an assumed value.
"""

UNKNOWN = "unknown"
OK = "ok"
VIOLATION = "violation"
_OPS = ("read", "write", "execute")
TRANSLATION_MODES = ("remap", "offset")
_DECODE_CONDITIONS_EVALUATED = ("always", "address_range")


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


def _mode_known(translations, ref):
    tr = translations.get(ref) if ref is not None else None
    return isinstance(tr, dict) and tr.get("kind") in TRANSLATION_MODES


def classify_overlap(a, b, translations=None):
    """Classify two overlapping regions: explicit_alias / unintended_overlap / unknown / conflict."""
    trs = translations or {}
    reasons = [f"translationRef {r.get('translationRef')} unresolved or mode unknown"
               for r in (a, b) if r.get("translationRef") is not None and not _mode_known(trs, r.get("translationRef"))]
    if a.get("aliasRef") != b.get("id") and b.get("aliasRef") != a.get("id"):
        if reasons:
            return {"class": UNKNOWN, "reasons": reasons}
        return {"class": "unintended_overlap", "reasons": []}
    owner = a if a.get("aliasRef") == b.get("id") else b
    if not owner.get("anchor"):
        reasons.append("alias evidence (anchor) missing")
    if not _mode_known(trs, owner.get("translationRef")):
        reasons.append("alias/remap mode missing or unknown")
    pa, pb = a.get("priority"), b.get("priority")
    if not _is_int(pa) or not _is_int(pb):
        reasons.append("decode priority missing")
    if reasons:
        return {"class": UNKNOWN, "reasons": reasons}
    if pa == pb:
        return {"class": "conflict", "reasons": ["decode priority tie"]}
    return {"class": "explicit_alias", "reasons": []}


def _evidence_issues(raw, trs):
    """Per region id, reasons that make any access touching the region unknown."""
    by_id = {}
    for r in raw:
        by_id.setdefault(r.get("id"), r)
    issues = {r.get("id"): [] for r in raw}
    for r in raw:
        rid = r.get("id")
        tref = r.get("translationRef")
        if tref is not None and not _mode_known(trs, tref):
            issues[rid].append("translationRef %s unresolved or mode unknown" % tref)
        aref = r.get("aliasRef")
        if aref is None:
            continue
        partner = by_id.get(aref)
        if partner is None or partner is r:
            issues[rid].append("aliasRef %s unresolved" % aref)
            continue
        verdict = classify_overlap(r, partner, trs)
        if verdict["class"] == UNKNOWN:
            issues[rid].extend(verdict["reasons"])
            issues[partner.get("id")].extend(verdict["reasons"])
    return {k: sorted(set(v)) for k, v in issues.items()}


def find_overlaps(space, regions, translations=None):
    """Pairwise overlap report. Invalid/unknown regions are reported, not silently skipped."""
    norm = [(r, normalize_region(space, r)) for r in regions]
    issues = [n for _, n in norm if n["status"] != OK]
    good = sorted(((n["start"], n["end"], r) for r, n in norm if n["status"] == OK),
                  key=lambda t: (t[0], t[1]))
    overlaps = []
    for i, (s1, e1, r1) in enumerate(good):
        for j in range(i + 1, len(good)):
            s2, e2, r2 = good[j]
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


def _error_spec(error_spec, kind):
    spec = (error_spec or {}).get(kind) or {}
    return {"response": spec.get("response", UNKNOWN), "sideEffect": spec.get("sideEffect", UNKNOWN)}


def _permission(perms, op):
    if perms is None:
        return None
    if isinstance(perms, dict):
        v = perms.get(op)
        return v if isinstance(v, bool) else None
    if isinstance(perms, list):
        return op in perms
    return None


def _undecided_reason(field, value):
    if value is None:
        return f"{field} not specified"
    state = value.get("state") if isinstance(value, dict) else value
    if state == "notApplicable":
        return f"{field} notApplicable"
    return f"{field} undetermined"


def _may_cover(region, start, end):
    if region["end"] is None:
        return True
    return max(region["base"], start) < min(region["end"], end)


def _judge(regions, start, end, access, error_spec, blockers):
    """Judge every byte segment of [start, end) with one decode rule.

    regions: dicts with id, start, end (bytes, end exclusive), priority, permissions, decodeCondition,
    issues (evidence reasons). blockers: reasons from regions whose extent is unknown or invalid.
    Decode miss, permission violation and crossing are separate events, each with its own response
    and side effect taken from error_spec only.
    """
    geometry, perm_reasons = list(blockers), []
    op = access.get("operation")
    if op not in _OPS:
        perm_reasons.append("operation undefined")
    cuts = sorted({start, end} | {p for r in regions for p in (r["start"], r["end"]) if start < p < end})
    hit_ids, miss, denied = [], False, False
    for lo in cuts[:-1]:
        cands = [r for r in regions if r["start"] <= lo < r["end"]]
        if not cands:
            miss = True
            continue
        for c in cands:
            geometry.extend(c.get("issues", []))
        if len(cands) > 1:
            prios = [r.get("priority") for r in cands]
            if not all(_is_int(p) for p in prios) or len(set(prios)) != len(prios):
                geometry.append("overlapping regions without decisive decode priority at %#x" % lo)
                continue
            cands = [max(cands, key=lambda r: r["priority"])]
        r = cands[0]
        if r["id"] not in hit_ids:
            hit_ids.append(r["id"])
        if r.get("decodeCondition") not in _DECODE_CONDITIONS_EVALUATED:
            geometry.append("decodeCondition of %s not evaluated" % r["id"])
        if op in _OPS:
            perm = _permission(r.get("permissions"), op)
            if perm is None:
                perm_reasons.append(_undecided_reason("permissions", r.get("permissions")))
            elif perm is False:
                denied = True
    events = []
    if miss:
        events.append({"kind": "decodeMiss", **_error_spec(error_spec, "decodeMiss")})
    if denied:
        events.append({"kind": "permission", "regions": hit_ids, **_error_spec(error_spec, "permission")})
    crossing = len(hit_ids) > 1 or (miss and bool(hit_ids))
    if crossing:
        events.append({"kind": "crossing", "regions": hit_ids, **_error_spec(error_spec, "crossing")})
    reasons = sorted(set(geometry + perm_reasons))
    if geometry:
        result = UNKNOWN
    elif not hit_ids:
        result = "decode_miss"
    elif crossing:
        result = "crossing"
    elif perm_reasons:
        result = UNKNOWN
    elif denied:
        result = "permission_denied"
    else:
        result = "hit"
    if result == UNKNOWN:
        status = UNKNOWN
    else:
        status = VIOLATION if events else OK
    return {"status": status, "result": result, "reasons": reasons,
            "reason": "; ".join(reasons) or None, "regions": hit_ids, "events": events}


def _check_region_access(space, regions, access):
    res = _check_analyzed_access(analyze_space(dict(space, regions=regions)), access)
    if res["result"] in (UNKNOWN, "invalid"):
        status = UNKNOWN
    elif res["events"] or res["result"] == "out_of_space":
        status = VIOLATION
    else:
        status = OK
    return {"status": status, "reasons": res["reasons"], "regions": res["regions"], "events": res["events"]}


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
    out = {"id": raw.get("id"), "base": None, "size": None, "end": None,
           "priority": raw.get("priority"), "aliasRef": raw.get("aliasRef"),
           "permissions": raw.get("permissions"),
           "decodeCondition": raw.get("decodeCondition"),
           "decodeAnchor": raw.get("decodeAnchor"),
           "errorSpecAnchor": raw.get("errorSpecAnchor"), "status": "ok", "reason": None}
    if base is None or size is None:
        out.update(status=UNKNOWN, reason="base/size missing or not an integer")
        return out
    out["base"], out["size"] = base * scale, size * scale
    out["end"] = (base + size) * scale
    if base < 0 or size <= 0:
        out.update(status="invalid", reason="base<0 or size<=0")
    elif not fits_address_width(base + size, bits):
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
    raw_regions = space.get("regions")
    if not isinstance(raw_regions, list):
        return _unknown_space(snapshot, profile, "regions not stated")
    regions = [_region(r, bits, scale) for r in raw_regions]
    ids = [r["id"] for r in regions]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        return _unknown_space(snapshot, profile, "region ids must be non-empty and unique")
    valid = sorted((r for r in regions if r["status"] == "ok"), key=lambda r: (r["base"], r["end"], r["id"]))
    raw = {r.get("id"): r for r in raw_regions}
    trs = space.get("translations") or {}
    if isinstance(trs, list):
        trs = {t.get("id"): t for t in trs if isinstance(t, dict)}
    issues = _evidence_issues(raw_regions, trs)
    for r in regions:
        r["issues"] = issues[r["id"]]
    overlaps = []
    for i, a in enumerate(valid):
        for j in range(i + 1, len(valid)):
            b = valid[j]
            if b["base"] >= a["end"]:
                break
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
            "addressBits": bits, "unitBytes": scale, "errorSpec": space.get("errorSpec") or {},
            "regions": regions, "overlaps": overlaps}


def _check_analyzed_access(analysis, access):
    """Judge every byte of an access against the analyzed regions."""
    res = {"snapshot": analysis.get("snapshot"), "profile": analysis.get("profile"),
           "access": dict(access), "result": UNKNOWN, "reasons": [], "regions": [],
           "evidence": [], "events": []}
    if analysis["status"] != "ok":
        res["reasons"] = [analysis["reason"]]
        return res
    addr, length = _int(access.get("address")), _int(access.get("lengthBytes"))
    if addr is None or length is None or addr < 0 or length <= 0:
        res.update(result="invalid", reasons=["address/lengthBytes must be integer, address>=0, length>0"])
        return res
    burst = access.get("burstKind")
    if burst not in (None, "single", "incr"):
        res["reasons"] = [_undecided_reason("burst address sequence", burst)]
        return res
    scale = analysis.get("unitBytes", 1)
    start = addr * scale
    end = start + length
    if not fits_address_width((end - 1) // scale + 1, analysis["addressBits"]):
        res.update(result="out_of_space", reasons=["access exceeds 2^addressBits"])
        return res
    regions = [dict(r, start=r["base"]) for r in analysis["regions"] if r["status"] == "ok"]
    blockers = [f"region {r['id']} extent unknown or invalid" for r in analysis["regions"]
                if r["status"] != "ok" and _may_cover(r, start, end)]
    j = _judge(regions, start, end, access, analysis.get("errorSpec"), blockers)
    by_id = {r["id"]: r for r in analysis["regions"]}
    res.update(result=j["result"], reasons=j["reasons"], regions=j["regions"], events=j["events"],
               evidence=[_evidence(by_id[i]) for i in j["regions"]])
    return res


def _with_reason(res):
    res["reason"] = "; ".join(res["reasons"]) or None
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
        return _with_reason(_check_analyzed_access(*args))
    raise TypeError("check_access takes (space, regions, access) or (analysis, access)")
