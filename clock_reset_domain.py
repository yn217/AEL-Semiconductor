"""Clock/reset/CDC analysis rules (docs/40 8.2). Pure functions over plain dicts.

Every verdict is "unknown" when the input lacks evidence. Nothing here proves
CDC safety; structure/spec comparison is reported separately from safety.
Inputs are draft shapes, not a formal schema.
"""
UNKNOWN = "unknown"
KINDS = ("level", "pulse", "multibit", "gray", "handshake", "async_fifo")
COHERENT_KINDS = ("gray", "handshake", "async_fifo")


def _diag(code, message, **extra):
    d = {"code": code, "message": message}
    d.update(extra)
    return d


def check_domain_relations(clocks, relations):
    """Per-mode relation of every clock pair. Equal frequency is never evidence of sync."""
    refs = {}
    for c in clocks:
        for mode in c.get("modes") or [None]:
            refs.setdefault(mode, {})[c["clockRef"]] = c
    declared = {}
    for r in relations:
        declared[(r.get("mode"), frozenset((r["a"], r["b"])))] = r["relation"]
    out = []
    for mode, by_ref in refs.items():
        names = sorted(by_ref)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                rel = declared.get((mode, frozenset((a, b))), UNKNOWN)
                if rel not in ("sync", "async"):
                    rel = UNKNOWN
                fa, fb = by_ref[a].get("frequencyHz"), by_ref[b].get("frequencyHz")
                item = {"mode": mode, "a": a, "b": b, "relation": rel,
                        "sameFrequency": fa is not None and fa == fb, "diagnostics": []}
                if item["sameFrequency"] and rel == UNKNOWN:
                    item["diagnostics"].append(_diag(
                        "same_frequency_not_sync",
                        "equal frequency is not evidence of synchronous relation"))
                out.append(item)
    return out


def classify_crossing(crossing):
    """Transfer category: gray/handshake/pulse/async_fifo/level/multibit, else unknown."""
    kind = crossing.get("transferKind")
    if kind in KINDS:
        return kind
    return UNKNOWN


def check_synchronizer(crossing):
    """Compare spec stages with RTL structure. Never asserts safety."""
    spec, rtl = crossing.get("specStages"), crossing.get("rtlStages")
    diags = []
    if spec is None or rtl is None:
        match = UNKNOWN
        diags.append(_diag("stages_unknown", "spec or RTL stage count missing"))
    elif spec == rtl:
        match = "match"
    else:
        match = "mismatch"
        diags.append(_diag("stages_mismatch", "spec %s stages, RTL %s stages" % (spec, rtl)))
    return {"structureMatch": match, "safety": "not_proven", "diagnostics": diags}


def check_coherence(crossing):
    """Independent per-bit synchronizers vs coherent transfer for multi-bit data."""
    width = crossing.get("width")
    kind = classify_crossing(crossing)
    if width is None:
        return {"coherence": UNKNOWN, "diagnostics": [_diag("width_unknown", "bus width missing")]}
    if width <= 1:
        return {"coherence": "single_bit", "diagnostics": []}
    if kind in COHERENT_KINDS:
        return {"coherence": "coherent", "diagnostics": []}
    if kind in ("multibit", "level", "pulse"):
        return {"coherence": "independent_bits", "diagnostics": [_diag(
            "multibit_independent_sync", "multi-bit bus synchronized per bit; coherence not guaranteed")]}
    return {"coherence": UNKNOWN, "diagnostics": [_diag("kind_unknown", "transfer kind missing")]}


def check_pulse(crossing):
    """Pulse transfer guarantee needs a specified minimum width."""
    if classify_crossing(crossing) != "pulse":
        return {"guarantee": "not_applicable", "diagnostics": []}
    if crossing.get("pulseMinWidth") is None:
        return {"guarantee": UNKNOWN, "diagnostics": [_diag(
            "pulse_width_undefined", "pulse minimum width undefined; no transfer guarantee")]}
    return {"guarantee": "spec_defined", "diagnostics": []}


def check_reset_deassert(reset):
    """Deassertion completion depends on the target clock's edges; never inferred."""
    stages = reset.get("syncStages")
    running = reset.get("targetClockRunning")
    if stages is None:
        return {"completion": UNKNOWN, "diagnostics": [_diag("sync_stages_unknown", "reset sync stages missing")]}
    if running is True:
        return {"completion": "after_%d_target_edges" % stages, "diagnostics": []}
    code = "target_clock_stopped" if running is False else "target_clock_state_unknown"
    return {"completion": UNKNOWN, "diagnostics": [_diag(
        code, "deassertion completes only on target clock edges; completion not inferred")]}


def check_reconvergence(crossing):
    """Flag signals of one source crossing into the destination via several paths."""
    flag = crossing.get("reconvergence")
    if flag is None:
        return {"reconvergence": UNKNOWN, "diagnostics": [_diag("reconvergence_unchecked", "no reconvergence data")]}
    if flag:
        return {"reconvergence": "candidate", "diagnostics": [_diag(
            "reconvergence_candidate", "paths reconverge after synchronization; needs review")]}
    return {"reconvergence": "none_reported", "diagnostics": []}


def check_gating(gating):
    """ICG enable/test enable and clock mux switching, each reported separately."""
    out = []
    for g in gating:
        kind, diags = g.get("kind"), []
        if kind == "icg":
            for key in ("enableSpec", "testEnableSpec"):
                if g.get(key) is None:
                    diags.append(_diag(key + "_missing", "%s not specified" % key))
        elif kind == "clock_mux":
            if g.get("switchCondition") is None:
                diags.append(_diag("switch_condition_missing", "clock mux switch condition not specified"))
            if g.get("glitchFree") is None:
                diags.append(_diag("glitch_free_unknown", "glitch-free switching not stated"))
        else:
            diags.append(_diag("kind_unknown", "unsupported gating kind"))
        out.append({"id": g.get("id"), "kind": kind,
                    "status": "ok" if not diags else UNKNOWN, "diagnostics": diags})
    return out


def reconcile_evidence(crossings, evidence):
    """Match STA/CDC/RDC reports to crossings by id; flag snapshot/mode mismatch."""
    by_id = {c["id"]: c for c in crossings}
    out = []
    for e in evidence:
        c = by_id.get(e.get("crossingId"))
        diags = []
        if c is None:
            diags.append(_diag("crossing_unmatched", "evidence matches no crossing"))
        else:
            if e.get("snapshot") != c.get("snapshot"):
                diags.append(_diag("snapshot_mismatch", "evidence snapshot differs from crossing"))
            if e.get("mode") != c.get("mode"):
                diags.append(_diag("mode_mismatch", "evidence mode differs from crossing"))
        out.append({"tool": e.get("tool"), "crossingId": e.get("crossingId"),
                    "status": "usable" if not diags else "rejected", "diagnostics": diags})
    return out


def analyze_crossing(crossing):
    return {"id": crossing.get("id"), "category": classify_crossing(crossing),
            "synchronizer": check_synchronizer(crossing), "coherence": check_coherence(crossing),
            "pulse": check_pulse(crossing), "reconvergence": check_reconvergence(crossing)}


def analyze(model):
    crossings = model.get("crossings", [])
    return {"relations": check_domain_relations(model.get("clocks", []), model.get("relations", [])),
            "crossings": [analyze_crossing(c) for c in crossings],
            "resets": [dict(signalRef=r.get("signalRef"), **check_reset_deassert(r))
                       for r in model.get("resets", [])],
            "gating": check_gating(model.get("gating", [])),
            "evidence": reconcile_evidence(crossings, model.get("evidence", []))}
