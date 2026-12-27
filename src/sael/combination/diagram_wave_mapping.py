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


def map_element(element, mappings, wave_signals):
    """element={stableId,instancePath,width,bitRange?,diagramRevision};
    mappings=[{elementId,waveSignalId,elementBits?,waveBits?,approved,diagramRevision,sourceDigest}];
    wave_signals={stableId:{instancePath,width,sourceDigest,runId,domain}}.
    Returns state, usable targets, bits left unmapped, rejected records, canShowValue."""
    want = _bits(element.get("bitRange"), element["width"])
    targets, rejected, stale, covered, approved_all, conflict = [], [], False, set(), True, False
    for m in mappings:
        if m.get("elementId") != element["stableId"]:
            continue
        sig = wave_signals.get(m.get("waveSignalId"))
        if sig is None:
            rejected.append((m.get("waveSignalId"), "missing-signal"))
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
        approved_all = approved_all and bool(m.get("approved"))
        targets.append(dict(waveSignalId=m["waveSignalId"], elementBits=sorted(ebits), waveBits=sorted(wbits)))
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
    if source["runId"] != target["runId"]:
        return dict(ok=False, reason="different-run")
    if source["timebase"] != target["timebase"] and not sync_basis:
        return dict(ok=False, reason="timebase-mismatch")
    if source["domain"] != target["domain"] and not sync_basis:
        return dict(ok=False, reason="domain-without-sync-basis")
    return dict(ok=True, reason=None)
