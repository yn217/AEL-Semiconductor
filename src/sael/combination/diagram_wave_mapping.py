"""Diagram element <-> waveform signal mapping states (GUI-022 sec. 2, 7; DW02/DW03).

Pure and read-only. Correspondence comes only from explicit mapping records;
names are never matched. Bit ranges are (msb, lsb) inclusive.
"""

EXACT, CANDIDATE, PARTIAL, UNRESOLVED, STALE = "EXACT", "CANDIDATE", "PARTIAL", "UNRESOLVED", "STALE"


def _bits(rng, width):
    if type(width) is not int or not 1 <= width <= 65536:
        raise ValueError("unsupported signal width")
    if rng is None:
        return set(range(width))
    if not isinstance(rng, (tuple, list)) or len(rng) != 2 or any(type(v) is not int for v in rng):
        raise ValueError("invalid bit range")
    msb, lsb = rng
    if min(msb, lsb) < 0 or max(msb, lsb) >= width:
        raise ValueError("bit range outside signal")
    return set(range(min(msb, lsb), max(msb, lsb) + 1))


def _ordered_bits(rng, width):
    # Range direction is significant for reversed and ascending declarations.
    first, last = rng if rng is not None else (width - 1, 0)
    step = 1 if last >= first else -1
    return range(first, last + step, step)


def map_element(element, mappings, wave_signals):
    """element={stableId,instancePath,width,bitRange?,diagramRevision};
    mappings=[{elementId,waveSignalId,elementBits?,waveBits?,approved,diagramRevision,sourceDigest}];
    wave_signals={stableId:{instancePath,width,sourceDigest,runId,domain}}.
    Returns state, usable targets, bits left unmapped, rejected records, canShowValue."""
    def identified(value):
        return isinstance(value, str) and bool(value.strip())

    if not all(identified(element.get(k)) for k in ("stableId", "instancePath", "diagramRevision")):
        raise ValueError("diagram identity and revision required")
    want = _bits(element.get("bitRange"), element["width"])
    targets, rejected, stale, covered, approved_all, conflict = [], [], False, set(), True, False
    for m in mappings:
        if m.get("elementId") != element["stableId"]:
            continue
        sig = wave_signals.get(m.get("waveSignalId"))
        if sig is None:
            rejected.append((m.get("waveSignalId"), "missing-signal"))
            continue
        if (not all(identified(sig.get(k)) for k in ("instancePath", "sourceDigest", "runId", "domain"))
                or not all(identified(m.get(k)) for k in ("diagramRevision", "sourceDigest"))):
            rejected.append((m.get("waveSignalId"), "missing-provenance"))
            continue
        if sig["instancePath"] != element["instancePath"]:
            rejected.append((m["waveSignalId"], "instance-mismatch"))
            continue
        try:
            ebits = _bits(m.get("elementBits"), element["width"])
            wbits = _bits(m.get("waveBits"), sig["width"])
        except ValueError:
            rejected.append((m["waveSignalId"], "bit-mismatch"))
            continue
        if len(ebits) != len(wbits) or not ebits <= want or max(wbits) >= sig["width"]:
            rejected.append((m["waveSignalId"], "bit-mismatch"))
            continue
        if m.get("diagramRevision") != element["diagramRevision"] or m.get("sourceDigest") != sig["sourceDigest"]:
            stale = True
            rejected.append((m["waveSignalId"], "stale"))
            continue
        if covered & ebits:
            conflict = True
            rejected.append((m["waveSignalId"], "overlapping-mapping"))
            continue
        covered |= ebits
        approved_all = approved_all and m.get("approved") is True
        pairs = list(zip(_ordered_bits(m.get("elementBits"), element["width"]),
                         _ordered_bits(m.get("waveBits"), sig["width"])))
        targets.append(dict(waveSignalId=m["waveSignalId"], elementBits=sorted(ebits),
                            waveBits=sorted(wbits), bitPairs=pairs))
    if stale:
        state = STALE
    elif conflict or not targets:
        state = UNRESOLVED
    elif covered != want:
        state = PARTIAL
    else:
        state = EXACT if approved_all else CANDIDATE
    return dict(state=state, targets=targets, unmappedBits=sorted(want - covered),
                rejected=rejected, canShowValue=state == EXACT)


def sync_cursor(source, target, sync_basis=None):
    """source/target={runId,domain,timebase}. A cursor moves between signals only for
    the same run, and across clock domains only with an explicit sync basis."""
    required = ("runId", "domain", "timebase")
    if any(not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip()
                                              for k in required) for item in (source, target)):
        return dict(ok=False, reason="missing-cursor-context")
    if source["runId"] != target["runId"]:
        return dict(ok=False, reason="different-run")
    def valid_basis():
        return (isinstance(sync_basis, dict) and sync_basis.get("approved") is True
                and isinstance(sync_basis.get("evidenceId"), str) and bool(sync_basis["evidenceId"])
                and sync_basis.get("runId") == source["runId"]
                and sync_basis.get("source") == {k: source[k] for k in ("domain", "timebase")}
                and sync_basis.get("target") == {k: target[k] for k in ("domain", "timebase")}
                and all(type(sync_basis.get(k)) is int and sync_basis[k] >= 0
                        for k in ("sourceTick", "targetTick")))
    if source["timebase"] != target["timebase"] and not valid_basis():
        return dict(ok=False, reason="timebase-mismatch")
    if source["domain"] != target["domain"] and not valid_basis():
        return dict(ok=False, reason="domain-without-sync-basis")
    return dict(ok=True, reason=None)


def map_cursor_tick(source, target, tick, sync_basis=None):
    """Map an exact tick using an approved, run-bound synchronization anchor.

    Return rational target ticks without rounding. A fractional tick is not a
    sampled target event and must not be presented as one.
    """
    from sael.verification.wave_model import unit_femtoseconds
    from fractions import Fraction
    if type(tick) is not int or tick < 0:
        return dict(ok=False, reason="invalid-tick")
    eligibility = sync_cursor(source, target, sync_basis)
    if not eligibility["ok"]:
        return eligibility
    try:
        su, tu = unit_femtoseconds(source["timebase"]), unit_femtoseconds(target["timebase"])
    except ValueError:
        return dict(ok=False, reason="unsupported-timebase")
    if source["domain"] == target["domain"] and source["timebase"] == target["timebase"]:
        mapped = Fraction(tick)
    else:
        mapped = Fraction(sync_basis["targetTick"]) + Fraction((tick - sync_basis["sourceTick"]) * su, tu)
    if mapped < 0:
        return dict(ok=False, reason="before-target-start")
    return dict(ok=True, reason=None, numerator=mapped.numerator, denominator=mapped.denominator,
                onSampleTick=mapped.denominator == 1)
