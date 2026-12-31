"""Clock/reset/CDC analysis rules (docs/40 8.2). Pure functions over plain dicts.

Every verdict is "unknown" when the input lacks evidence. Nothing here proves
CDC safety; structure/spec comparison is reported separately from safety.
Inputs are draft shapes, not a formal schema.
"""
import math

UNKNOWN = "unknown"
KINDS = ("level", "pulse", "multibit", "gray", "handshake", "async_fifo")
EVIDENCE_CATEGORIES = ("cdc", "rdc", "sta")
COHERENT_KINDS = ("gray", "handshake", "async_fifo")


def _diag(code, message, **extra):
    d = {"code": code, "message": message}
    d.update(extra)
    return d


def _frequency_known(value):
    return type(value) in (int, float) and value > 0 and (type(value) is int or math.isfinite(value))


def check_domain_relations(clocks, relations):
    """Per-mode relation of every clock pair. Equal frequency is never evidence of sync."""
    refs, ambiguous = {}, set()
    for c in clocks:
        ref = c.get("clockRef")
        if not isinstance(ref, str) or not ref or ref == UNKNOWN:
            continue
        modes = c.get("modeRefs", c.get("modes"))
        for mode in modes if isinstance(modes, list) and modes else [None]:
            by_ref = refs.setdefault(mode, {})
            if ref in by_ref:
                ambiguous.add((mode, ref))
            by_ref[ref] = c
    declared = {}
    for r in relations:
        key = (r.get("mode"), frozenset((r["a"], r["b"])))
        declared.setdefault(key, set()).add(r.get("relation", UNKNOWN))
    out = []
    for mode, by_ref in refs.items():
        names = sorted(by_ref)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                values = declared.get((mode, frozenset((a, b))), set())
                rel = next(iter(values)) if len(values) == 1 else UNKNOWN
                if rel not in ("sync", "async"):
                    rel = UNKNOWN
                fa, fb = by_ref[a].get("frequencyHz"), by_ref[b].get("frequencyHz")
                known_frequency = _frequency_known(fa) and _frequency_known(fb)
                item = {"mode": mode, "a": a, "b": b, "relation": rel,
                        "sameFrequency": known_frequency and fa == fb, "diagnostics": []}
                if (mode, a) in ambiguous or (mode, b) in ambiguous:
                    item.update(relation=UNKNOWN, sameFrequency=False)
                    item["diagnostics"].append(_diag("ambiguous_clock", "duplicate clock reference in mode"))
                if len(values) > 1:
                    item["diagnostics"].append(_diag("relation_conflict", "conflicting relations in the same mode"))
                if item["sameFrequency"] and rel == UNKNOWN:
                    item["diagnostics"].append(_diag(
                        "same_frequency_not_sync",
                        "equal frequency is not evidence of synchronous relation"))
                out.append(item)
    return out


STRUCTURE_FEATURES = {"dual_clock_fifo": "async_fifo", "gray_encoder": "gray",
                      "req_ack": "handshake", "toggle_sync": "pulse"}


def classify_crossing_detail(crossing):
    """Category from RTL structure features, cross-checked with the declared transferKind.

    Structure features (crossing["structure"]) are tags extracted from RTL. Gray pointers
    inside a dual-clock FIFO belong to the FIFO. Several unrelated features, or a feature
    that contradicts the declared kind, give unknown. A declared kind alone is reported as
    declared_only, not as a structural determination.
    """
    declared = crossing.get("transferKind")
    declared = declared if declared in KINDS else None
    diags = []
    found = {STRUCTURE_FEATURES[f] for f in crossing.get("structure") or [] if f in STRUCTURE_FEATURES}
    if "async_fifo" in found:
        found.discard("gray")
    if len(found) > 1:
        return {"category": UNKNOWN, "basis": "unknown", "diagnostics": [_diag(
            "structure_ambiguous", "RTL structure matches several transfer kinds: " + ", ".join(sorted(found)))]}
    if found:
        kind = next(iter(found))
        if declared and declared != kind:
            return {"category": UNKNOWN, "basis": "unknown", "diagnostics": [_diag(
                "kind_conflict", "declared %s but RTL structure shows %s" % (declared, kind))]}
        return {"category": kind, "basis": "structure" if not declared else "structure_and_declared",
                "diagnostics": diags}
    if declared:
        return {"category": declared, "basis": "declared_only", "diagnostics": [_diag(
            "declared_only", "transfer kind not confirmed by RTL structure")]}
    return {"category": UNKNOWN, "basis": "unknown", "diagnostics": []}


def classify_crossing(crossing):
    """Transfer category: gray/handshake/pulse/async_fifo/level/multibit, else unknown."""
    return classify_crossing_detail(crossing)["category"]


def _stated(value):
    return value is not None and value != UNKNOWN


def check_synchronizer(crossing):
    """Compare spec stages with RTL structure. Never asserts safety."""
    spec = crossing.get("specStages", crossing.get("stages"))
    rtl = crossing.get("rtlStages")
    if not _stated(spec):
        spec = None
    if not _stated(rtl):
        rtl = None
    diags = []
    if any(v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1) for v in (spec, rtl)):
        match = UNKNOWN
        diags.append(_diag("stages_invalid", "stage count must be an integer >= 1"))
    elif spec is None or rtl is None:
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
    if isinstance(width, bool) or not isinstance(width, int) or width < 1:
        return {"coherence": UNKNOWN, "diagnostics": [_diag("width_invalid", "bus width must be an integer >= 1")]}
    if width == 1:
        return {"coherence": "single_bit", "diagnostics": []}
    if kind in COHERENT_KINDS:
        basis = classify_crossing_detail(crossing)["basis"]
        if basis == "declared_only":
            return {"coherence": UNKNOWN, "diagnostics": [_diag(
                "coherence_unconfirmed", "coherent transfer declared but not confirmed by RTL structure")]}
        return {"coherence": "coherent", "basis": basis, "safety": "not_proven", "diagnostics": []}
    if kind in ("multibit", "level", "pulse"):
        return {"coherence": "independent_bits", "diagnostics": [_diag(
            "multibit_independent_sync", "multi-bit bus synchronized per bit; coherence not guaranteed")]}
    return {"coherence": UNKNOWN, "diagnostics": [_diag("kind_unknown", "transfer kind missing")]}


def check_pulse(crossing):
    """Pulse transfer guarantee needs a specified minimum width."""
    if classify_crossing(crossing) != "pulse":
        return {"guarantee": "not_applicable", "diagnostics": []}
    width = crossing.get("pulseMinWidth")
    valid_width = ((type(width) is int and width > 0) or
                   (type(width) is float and math.isfinite(width) and width > 0) or
                   (isinstance(width, str) and bool(width.strip()) and width != UNKNOWN))
    if not valid_width:
        return {"guarantee": UNKNOWN, "diagnostics": [_diag(
            "pulse_width_undefined", "pulse minimum width undefined; no transfer guarantee")]}
    return {"guarantee": "spec_defined", "diagnostics": []}


def compare_pulse_timing(crossing):
    """Compare stated pulse constraints to observations in the same unit.

    Passing a width/interval check does not establish CDC transfer safety.
    """
    if classify_crossing(crossing) != 'pulse':
        return dict(status='not_applicable', checks={}, safety='not_proven')
    timing = crossing.get('pulseTiming')
    if not isinstance(timing, dict):
        return dict(status=UNKNOWN, checks={}, safety='not_proven')
    anchors = timing.get('sourceAnchors')
    unit = timing.get('unit')
    if (not isinstance(anchors, list) or not anchors or not all(isinstance(a, str) and a for a in anchors)
            or not isinstance(unit, str) or not unit or timing.get('observedUnit') != unit):
        return dict(status=UNKNOWN, checks={}, safety='not_proven')

    def number(value):
        return type(value) in (int, float) and value > 0 and (type(value) is int or math.isfinite(value))

    checks = {}
    for name, minimum, observed in (('width', 'minimumWidth', 'observedWidth'),
                                    ('interval', 'minimumInterval', 'observedInterval')):
        low, value = timing.get(minimum), timing.get(observed)
        checks[name] = (UNKNOWN if not number(low) or not number(value) else
                        'meets_constraint' if value >= low else 'violates_constraint')
    status = ('violation' if 'violates_constraint' in checks.values() else
              UNKNOWN if UNKNOWN in checks.values() else 'constraints_met')
    return dict(status=status, checks=checks, unit=unit, sourceAnchors=list(anchors), safety='not_proven')


def check_reset_deassert(reset):
    """Deassertion completion depends on the target clock's edges; never inferred."""
    stages = reset.get("syncStages")
    running = reset.get("targetClockRunning")
    if type(stages) is not int or stages < 1:
        return {"completion": UNKNOWN, "diagnostics": [_diag("sync_stages_unknown", "reset sync stages missing")]}
    if "targetClockRefs" in reset:
        targets = reset["targetClockRefs"]
        if not (isinstance(targets, list) and targets and all(_stated(t) and isinstance(t, str) for t in targets)):
            return {"completion": UNKNOWN, "diagnostics": [_diag(
                "target_clock_unmapped", "reset has no determined target clock; completion not inferred")]}
    if "targetClockStates" in reset:
        targets, states = reset.get("targetClockRefs"), reset.get("targetClockStates")
        if not isinstance(targets, list) or not targets or not isinstance(states, dict):
            return {"completion": UNKNOWN, "diagnostics": [_diag("target_clock_unmapped", "target clock states unavailable")]}
        per_target, diags = {}, []
        edge = reset.get("targetEdge")
        for target in targets:
            state = states.get(target)
            count = state.get("edgesSinceRelease") if isinstance(state, dict) else None
            if (edge not in ("posedge", "negedge") or not isinstance(state, dict) or state.get("edge") != edge
                    or type(count) is not int or count < 0):
                per_target[target] = UNKNOWN
                diags.append(_diag("target_edges_unknown", "qualifying target edges not established", target=target))
            else:
                per_target[target] = "complete" if count >= stages else "pending"
        completion = UNKNOWN if UNKNOWN in per_target.values() else "pending" if "pending" in per_target.values() else "complete"
        return dict(completion=completion, targets=per_target, diagnostics=diags)
    if running is True:
        return {"completion": "after_%d_target_edges" % stages, "diagnostics": []}
    code = "target_clock_stopped" if running is False else "target_clock_state_unknown"
    return {"completion": UNKNOWN, "diagnostics": [_diag(
        code, "deassertion completes only on target clock edges; completion not inferred")]}


def check_reconvergence(crossing):
    """Flag signals of one source crossing into the destination via several paths."""
    syncs = crossing.get("synchronizers")
    if syncs is not None:
        by_sink = {}
        for s in syncs:
            for sink in s.get("sinks") or []:
                by_sink.setdefault(sink, set()).add(s.get("id"))
        shared = {k: sorted(map(str, v)) for k, v in by_sink.items() if len(v) > 1}
        if shared:
            return {"reconvergence": "detected", "sinks": shared, "diagnostics": [_diag(
                "reconvergence_detected", "synchronizer outputs reach the same sink: " + ", ".join(sorted(shared)))]}
        return {"reconvergence": "none_in_given_structure", "diagnostics": []}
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
            for key, rtl in (("enableSpec", "rtlEnable"), ("testEnableSpec", "rtlTestEnable")):
                if not _stated(g.get(key)):
                    diags.append(_diag(key + "_missing", "%s not specified" % key))
                elif _stated(g.get(rtl)) and g[key] != g[rtl]:
                    diags.append(_diag(key + "_mismatch", "spec %s, RTL %s" % (g[key], g[rtl])))
            compared = _stated(g.get("rtlEnable")) and _stated(g.get("rtlTestEnable"))
        elif kind == "clock_mux":
            if not _stated(g.get("switchCondition")):
                diags.append(_diag("switch_condition_missing", "clock mux switch condition not specified"))
            elif _stated(g.get("rtlSelect")) and g["switchCondition"] != g["rtlSelect"]:
                diags.append(_diag("switch_condition_mismatch", "spec %s, RTL %s" % (g["switchCondition"], g["rtlSelect"])))
            if not isinstance(g.get("glitchFree"), bool):
                diags.append(_diag("glitch_free_unknown", "glitch-free switching not stated"))
            elif g["glitchFree"] and g.get("rtlGlitchFreeStructure") is False:
                diags.append(_diag("glitch_free_not_in_rtl", "glitch-free stated but RTL structure not confirmed"))
            compared = _stated(g.get("rtlSelect")) and isinstance(g.get("rtlGlitchFreeStructure"), bool)
        else:
            diags.append(_diag("kind_unknown", "unsupported gating kind"))
            compared = False
        if not diags and not compared:
            diags.append(_diag("rtl_not_compared", "no RTL value to compare; not confirmed"))
        out.append({"id": g.get("id"), "kind": kind, "rtlCompared": compared,
                    "status": "ok" if not diags else UNKNOWN, "diagnostics": diags})
    return out


def reconcile_evidence(crossings, evidence):
    """Match STA/CDC/RDC reports to crossings by id; flag snapshot/mode mismatch."""
    by_id, ambiguous = {}, set()
    for crossing in crossings:
        cid = crossing.get("id")
        if not isinstance(cid, str) or not cid:
            continue
        if cid in by_id:
            ambiguous.add(cid)
        else:
            by_id[cid] = crossing
    out = []
    for e in evidence:
        cid = e.get("crossingId")
        c = by_id.get(cid) if isinstance(cid, str) else None
        diags = []
        if e.get("category") is not None and e["category"] not in EVIDENCE_CATEGORIES:
            diags.append(_diag("category_unsupported", "evidence category must be cdc, rdc or sta"))
        if isinstance(cid, str) and cid in ambiguous:
            diags.append(_diag("crossing_ambiguous", "evidence matches multiple crossings"))
        elif c is None:
            diags.append(_diag("crossing_unmatched", "evidence matches no crossing"))
        else:
            for key in ("snapshot", "mode", "profile"):
                ev, cv = e.get(key), c.get(key)
                if ev is None or cv is None:
                    diags.append(_diag(key + "_unknown", "%s missing on evidence or crossing" % key))
                elif ev != cv:
                    diags.append(_diag(key + "_mismatch", "evidence %s differs from crossing" % key))
        rejected = any(not d["code"].endswith("_unknown") for d in diags)
        status = "rejected" if rejected else (UNKNOWN if diags else "usable")
        out.append({"tool": e.get("tool"), "category": e.get("category"), "ruleId": e.get("ruleId"),
                    "crossingId": e.get("crossingId"), "status": status,
                    "safety": "not_proven", "diagnostics": diags})
    return out


def evidence_from_report(raw, category, links, profile=None):
    """Parse a docs/25 STA/CDC/RDC text report (sta_cdc_text) into evidence entries.

    links maps the report line number to {"crossingId", "snapshot", "mode"}; the report
    itself carries none of these, so an unlinked result gets crossingId None and is
    rejected by reconcile_evidence instead of being guessed. A passing/empty report
    is never converted to a safety claim.
    """
    import sta_cdc_text
    header, results, unsupported = sta_cdc_text.parse(raw)
    out = []
    for number, level, rule, message, _file, _line in results:
        link = links.get(number) or {}
        out.append({"tool": header.get("tool"), "toolVersion": header.get("version"), "category": category,
                    "ruleId": rule, "level": level, "message": message, "line": number,
                    "crossingId": link.get("crossingId"), "snapshot": link.get("snapshot"),
                    "mode": link.get("mode"), "profile": profile})
    return out, unsupported


def analyze_crossing(crossing):
    detail = classify_crossing_detail(crossing)
    return {"id": crossing.get("id"), "category": detail["category"], "categoryBasis": detail["basis"],
            "categoryDiagnostics": detail["diagnostics"],
            "synchronizer": check_synchronizer(crossing), "coherence": check_coherence(crossing),
            "pulse": check_pulse(crossing), "pulseTiming": compare_pulse_timing(crossing),
            "reconvergence": check_reconvergence(crossing)}


def analyze(model):
    crossings = model.get("crossings", [])
    return {"relations": check_domain_relations(model.get("clocks", []), model.get("relations", [])),
            "crossings": [analyze_crossing(c) for c in crossings],
            "resets": [dict(signalRef=r.get("signalRef"), **check_reset_deassert(r))
                       for r in model.get("resets", [])],
            "gating": check_gating(model.get("gating", [])),
            "evidence": reconcile_evidence(crossings, model.get("evidence", []))}


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Analyze a clock/reset/CDC model JSON (docs/40 8.2)")
    parser.add_argument("model")
    args = parser.parse_args()
    with open(args.model, encoding="utf-8") as stream:
        print(json.dumps(analyze(json.load(stream)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
