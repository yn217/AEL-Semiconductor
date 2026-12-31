"""Interrupt analysis rules (docs/45 §9.2, IRQ-D01..D05). CANDIDATE contract: docs/45 §9 is an unadopted extension
proposal, so this is a library only and adds no schema/OpenAPI type.

raw event / pending / mask / IRQ / ack are separate observations. Any rule the source spec does not state
(mask stage, clear x set priority, level re-notify, reset value, multi-source priority, polarity, trigger kind)
yields UNKNOWN; nothing is guessed from RTL. CSR details are delegated to csr_model (docs/37), CDC to clock_reset_domain (docs/40).
"""
import clock_reset_domain
import csr_model

UNKNOWN = "unknown"
TRIGGERS = ("edge", "level")
POLARITIES = ("high", "low")
MASK_STAGES = ("pending_gate", "notify_gate")      # mask suppresses pending generation / only the IRQ notification
CLEAR_SET = ("hw_set", "sw_clear")
LEVEL_RENOTIFY = ("re_pend", "stay_clear")        # level still asserted after clear: pends again / stays cleared


def _bit(value, name):
    if type(value) is not int or value not in (0, 1):
        raise ValueError(f"{name} must be 0 or 1")
    return value


def _anchors(spec):
    refs = spec.get("sourceAnchorRefs")
    return list(refs) if isinstance(refs, (list, tuple)) else []


def check_source(spec, csr_field=None, destination_domain=None, csr_register=None, crossing=None, clocks=(), relations=()):
    """Findings for rules the spec leaves undefined, plus CSR (37) / CDC (40) cross references.

    Every finding carries `sourceAnchorRefs` (the anchors of the source spec; an empty list means no evidence was supplied).
    csr_register ({width, fields}) is checked with csr_model; crossing/clocks/relations with clock_reset_domain.
    """
    f = []
    for key, allowed, code in (("triggerKind", TRIGGERS, "TRIGGER_UNKNOWN"), ("polarity", POLARITIES, "POLARITY_UNKNOWN"),
                               ("maskStage", MASK_STAGES, "MASK_STAGE_UNKNOWN"), ("clearSetPriority", CLEAR_SET, "CLEAR_SET_PRIORITY_UNKNOWN")):
        if spec.get(key) is not None and spec[key] not in allowed:
            raise ValueError(f"{key} must be one of {allowed}")
        if spec.get(key) is None:
            f.append(dict(code=code))
    if spec.get("triggerKind") == "level" and spec.get("levelRenotify") not in LEVEL_RENOTIFY:
        f.append(dict(code="LEVEL_RENOTIFY_UNKNOWN"))
    if type(spec.get("resetPending")) is not int or spec["resetPending"] not in (0, 1):
        f.append(dict(code="RESET_PENDING_UNKNOWN"))
    for item in f:
        item["status"] = UNKNOWN
    if csr_field is not None:
        f += _csr_field_findings(spec, csr_field)
    if csr_register is not None:
        f += _csr_register_findings(spec, csr_register)
    if destination_domain is not None and spec.get("domainRef") != destination_domain and not spec.get("domainCrossingRef"):
        f.append(dict(code="CDC_CROSSING_UNREFERENCED", source=spec.get("domainRef"), destination=destination_domain))
    if crossing is not None:
        f += _cdc_findings(spec, crossing, destination_domain, clocks, relations)
    anchors = _anchors(spec)
    for item in f:
        item["sourceAnchorRefs"] = list(anchors)
    return f


def _csr_field_findings(spec, csr_field):
    f = []
    if csr_field.get("access") != "W1C" and spec.get("clearRule") == "sw_w1c":
        f.append(dict(code="CSR_ACCESS_MISMATCH", access=csr_field.get("access")))
    if csr_field.get("reset") is not None and spec.get("resetPending") in (0, 1) and csr_field["reset"] != spec["resetPending"]:
        f.append(dict(code="CSR_RESET_MISMATCH", csr=csr_field["reset"], source=spec.get("resetPending")))
    return f


def _csr_register_findings(spec, register):
    """Cross-check the source against a docs/37 register (csr_model): field lookup, csr_model's own findings, W1C/reset/priority."""
    name = spec.get("csrFieldRef")
    fields = register.get("fields") or []
    field = next((x for x in fields if x.get("name") == name), None) if name is not None else None
    if field is None:
        return [dict(code="CSR_FIELD_UNRESOLVED", ref=name, status=UNKNOWN)]
    f = []
    for finding in csr_model.check_register(register.get("width"), fields):
        if finding.get("name") == name or finding["code"] == "BAD_WIDTH":
            f.append(dict(finding, code="CSR_" + finding["code"]))
    f += _csr_field_findings(spec, field)
    declared = field.get("priority")
    if declared is not None and declared not in CLEAR_SET:
        raise ValueError("csr field priority must be hw_set or sw_clear")
    if declared is not None and spec.get("clearSetPriority") is not None and declared != spec["clearSetPriority"]:
        f.append(dict(code="CSR_PRIORITY_MISMATCH", csr=declared, source=spec["clearSetPriority"]))
    return f


def _cdc_findings(spec, crossing, destination_domain, clocks, relations):
    """Cross-check the source with a docs/40 crossing (clock_reset_domain). Safety is never asserted here."""
    f = []
    if spec.get("domainCrossingRef") and crossing.get("id") != spec["domainCrossingRef"]:
        f.append(dict(code="CDC_CROSSING_REF_MISMATCH", ref=spec["domainCrossingRef"], found=crossing.get("id")))
    result = clock_reset_domain.analyze_crossing(crossing)
    if result["category"] == clock_reset_domain.UNKNOWN:
        f.append(dict(code="CDC_TRANSFER_KIND_UNKNOWN", status=UNKNOWN))
    for part in ("synchronizer", "coherence", "pulse", "reconvergence"):
        for diag in result[part]["diagnostics"]:
            f.append(dict(code="CDC_" + diag["code"].upper(), message=diag["message"], status=UNKNOWN))
    src, dst = spec.get("domainRef"), destination_domain
    if src is not None and dst is not None and src != dst:
        rel = [r for r in clock_reset_domain.check_domain_relations(clocks, relations)
               if {r["a"], r["b"]} == {src, dst}]
        if not rel or any(r["relation"] == UNKNOWN for r in rel):
            f.append(dict(code="CDC_RELATION_UNKNOWN", source=src, destination=dst, status=UNKNOWN))
    return f


def source_payload(source_id, spec, snapshot, profile, verification=None, **cross):
    """Core judgement for one source, shipped to the API/UI: each rule is `defined` or `unknown`, plus anchored findings."""
    findings = check_source(spec, **cross)
    anchors = _anchors(spec)
    rules = []
    for key in ("triggerKind", "polarity", "maskStage", "clearSetPriority", "levelRenotify", "resetPending"):
        if key == "levelRenotify" and spec.get("triggerKind") != "level":
            continue
        value = spec.get(key)
        if key == "levelRenotify":
            ok = value in LEVEL_RENOTIFY
        elif key == "resetPending":
            ok = value in (0, 1) and not isinstance(value, bool)
        else:
            ok = value is not None
        rules.append(dict(rule=key, state="defined" if ok else UNKNOWN, value=value if ok else None, sourceAnchorRefs=list(anchors)))
    from sael.core.hardware_verification_trace import trace_payload
    return dict(id=source_id, snapshot=snapshot, profile=profile, rules=rules, findings=findings,
                verificationTrace=trace_payload(verification, snapshot, profile), sourceAnchorRefs=list(anchors))


def _active(spec, event):
    polarity = spec.get("polarity")
    if polarity not in POLARITIES:
        return UNKNOWN
    return int(event == (1 if polarity == "high" else 0))


def step(spec, pending, event, prev_event, mask, clear=0, reset=0):
    """One cycle of one source. Returns separate rawEvent/pending/mask/irq/ack observations (values 0, 1 or UNKNOWN)."""
    for name, v in (("pending", pending), ("event", event), ("prev_event", prev_event), ("mask", mask),
                    ("clear", clear), ("reset", reset)):
        _bit(v, name)
    if reset:
        reset_pending = spec.get("resetPending")
        nxt = reset_pending if type(reset_pending) is int and reset_pending in (0, 1) else UNKNOWN
    else:
        nxt = _next_pending(spec, pending, event, prev_event, mask, clear)
    return dict(rawEvent=event, pending=nxt, mask=mask, irq=_irq(spec, nxt, mask), ack=clear)


def _next_pending(spec, pending, event, prev_event, mask, clear):
    active = _active(spec, event)
    trigger = spec.get("triggerKind")
    if trigger not in TRIGGERS or active == UNKNOWN:
        return UNKNOWN
    if trigger == "edge":
        raised = int(active == 1 and _active(spec, prev_event) == 0)
    else:
        raised = active
    if raised and mask:
        stage = spec.get("maskStage")
        if stage not in MASK_STAGES:
            return UNKNOWN
        if stage == "pending_gate":
            raised = 0
    if trigger == "level" and clear and raised:
        renotify = spec.get("levelRenotify")
        if renotify not in LEVEL_RENOTIFY:
            return UNKNOWN
        if renotify == "stay_clear":
            raised = 0
    if clear and raised:
        return {"hw_set": 1, "sw_clear": 0}.get(spec.get("clearSetPriority"), UNKNOWN)
    if clear:
        return 0
    return 1 if raised else pending


def _irq(spec, pending, mask):
    if pending == UNKNOWN:
        return UNKNOWN
    if pending == 0:
        return 0
    if not mask:
        return 1
    if spec.get("maskStage") == "notify_gate":
        return 0
    return UNKNOWN          # pending already set while masked: the spec does not say whether IRQ drops


def trace_view(spec, trace, anchors=None):
    """Cycle table of one source: Core's pending/IRQ per cycle next to the expected values, each compared as match/mismatch/unknown."""
    rows, pending, prev_event = [], UNKNOWN, None
    for index, cycle in enumerate(trace):
        if not isinstance(cycle, dict) or not isinstance(cycle.get("expected", {}), dict):
            raise ValueError("trace cycle must be an object with object expectations")
        event, mask, clear, reset = cycle.get("event"), cycle.get("mask"), cycle.get("clear"), cycle.get("reset")
        previous = cycle.get("prevEvent", prev_event)
        bits = lambda *values: all(type(v) is int and v in (0, 1) for v in values)
        if bits(reset) and reset == 1:
            nxt = spec.get("resetPending", UNKNOWN)
            nxt = nxt if bits(nxt) else UNKNOWN
            out = dict(pending=nxt, irq=_irq(spec, nxt, mask) if bits(mask) else UNKNOWN)
        elif bits(event, mask, clear, reset) and (bits(previous) or spec.get("triggerKind") == "level"):
            nxt = _next_pending(spec, pending, event, previous if bits(previous) else event, mask, clear)
            out = dict(pending=nxt, irq=_irq(spec, nxt, mask))
        else:
            out = dict(pending=UNKNOWN, irq=UNKNOWN)
        ack = cycle.get("ack", clear if spec.get("ackIsClear") is True else None)
        observed = dict(rawEvent=event if bits(event) else UNKNOWN, mask=mask if bits(mask) else UNKNOWN,
                        ack=ack if bits(ack) else UNKNOWN, pending=out["pending"], irq=out["irq"])
        pending, prev_event = observed["pending"], event
        expected = cycle.get("expected", {})
        comparison = {}
        for key in ("rawEvent", "pending", "mask", "irq", "ack"):
            if key not in expected:
                comparison[key] = "no_expectation"
            elif observed[key] == UNKNOWN:
                comparison[key] = UNKNOWN
            else:
                comparison[key] = "match" if observed[key] == expected[key] else "mismatch"
        rows.append(dict(cycle=index, rawEvent=event, mask=mask, observed=observed, expected=expected,
                         comparison=comparison, sourceAnchorRefs=list(anchors or [])))
    return rows


def arbitrate(pendings, order=None):
    """Winner among simultaneously pending sources; unknown unless the spec supplies an order covering them all."""
    if any(type(v) is not int or v not in (0, 1) for v in pendings.values()):
        return dict(status=UNKNOWN, reason="PENDING_UNKNOWN")
    active = [name for name, v in pendings.items() if v == 1]
    if len(active) <= 1:
        return dict(status="determined", winner=active[0] if active else None)
    if (not isinstance(order, (list, tuple)) or any(not isinstance(n, str) for n in order) or len(set(order)) != len(order)
            or any(name not in order for name in active)):
        return dict(status=UNKNOWN, reason="PRIORITY_UNDEFINED", candidates=active)
    return dict(status="determined", winner=min(active, key=order.index))


def compare_sampled_trace(spec, stimuli, samples, *, snapshot, profile, sample_snapshot, sample_profile, anchors=()):
    """Compare independently supplied observations against the specification model.

    Cycles must start at zero and be contiguous to preserve pending history.
    Missing or unknown samples never establish a match.
    """
    if not snapshot or not profile or (snapshot, profile) != (sample_snapshot, sample_profile):
        return dict(status="stale", reason="scope_mismatch", rows=[])
    if not isinstance(stimuli, list) or not isinstance(samples, list):
        raise ValueError("stimuli and samples must be lists")
    if any(not isinstance(row, dict) or type(row.get("cycle")) is not int or row["cycle"] != i
           for i, row in enumerate(stimuli)):
        raise ValueError("stimulus cycles must be contiguous from zero")
    indexed = {}
    for sample in samples:
        if (not isinstance(sample, dict) or type(sample.get("cycle")) is not int
                or not 0 <= sample["cycle"] < len(stimuli) or sample["cycle"] in indexed):
            raise ValueError("invalid or duplicate sample cycle")
        indexed[sample["cycle"]] = sample
    predictions = trace_view(spec, stimuli, anchors)
    rows, mismatch, unknown = [], False, not bool(predictions)
    for prediction in predictions:
        cycle = prediction["cycle"]
        sample = indexed.get(cycle, {})
        expected = prediction["observed"]
        comparison = {}
        for key in ("rawEvent", "pending", "mask", "irq", "ack"):
            actual = sample.get(key)
            if type(actual) is not int or actual not in (0, 1) or expected[key] == UNKNOWN:
                comparison[key] = UNKNOWN
                unknown = True
            else:
                comparison[key] = "match" if actual == expected[key] else "mismatch"
                mismatch |= comparison[key] == "mismatch"
        rows.append(dict(cycle=cycle, expected=expected, sampled={k: sample.get(k) for k in comparison},
                         comparison=comparison, sourceAnchorRefs=list(anchors)))
    return dict(status="mismatch" if mismatch else UNKNOWN if unknown else "match", rows=rows,
                snapshot=snapshot, profile=profile, lane="sample_comparison")


def compare_arbitration_trace(specs, stimuli, samples, order=None, *, snapshot, profile, sample_snapshot, sample_profile):
    """Compare sampled per-source signals and arbitration with independently specified priority.

    Each source has its own contiguous stimulus and sample stream. Winner samples
    use a separate stream of {cycle, winner}; a null winner means no interrupt.
    """
    if not snapshot or not profile or (snapshot, profile) != (sample_snapshot, sample_profile):
        return dict(status="stale", reason="scope_mismatch", rows=[])
    if (not isinstance(specs, dict) or not specs or not isinstance(stimuli, dict) or not isinstance(samples, dict)
            or not isinstance(samples.get("sources", {}), dict) or set(stimuli) != set(specs)):
        raise ValueError("one stimulus stream per source required")
    lengths = {len(stream) for stream in stimuli.values()}
    if len(lengths) != 1 or set(samples.get("sources", {})) - set(specs):
        raise ValueError("inconsistent source streams")
    count = lengths.pop()
    comparisons = {name: compare_sampled_trace(spec, stimuli[name], samples.get("sources", {}).get(name, []),
        snapshot=snapshot, profile=profile, sample_snapshot=sample_snapshot, sample_profile=sample_profile)
        for name, spec in specs.items()}
    winners = {}
    for item in samples.get("winners", []):
        cycle = item.get("cycle") if isinstance(item, dict) else None
        if type(cycle) is not int or not 0 <= cycle < count or cycle in winners:
            raise ValueError("invalid or duplicate winner cycle")
        winners[cycle] = item
    rows = []
    for cycle in range(count):
        expected = arbitrate({name: comparison["rows"][cycle]["expected"]["pending"]
                              for name, comparison in comparisons.items()}, order)
        actual = winners.get(cycle, {})
        if expected["status"] != "determined" or "winner" not in actual:
            verdict = UNKNOWN
        else:
            verdict = "match" if expected["winner"] == actual["winner"] else "mismatch"
        rows.append(dict(cycle=cycle, expected=expected, sampled=actual.get("winner"), comparison=verdict))
    statuses = [c["status"] for c in comparisons.values()] + [r["comparison"] for r in rows]
    status = "mismatch" if "mismatch" in statuses else UNKNOWN if not rows or UNKNOWN in statuses else "match"
    return dict(status=status, rows=rows, sources=comparisons, snapshot=snapshot, profile=profile,
                lane="sample_comparison")


def step_all(specs, pendings, events, prev_events, masks, clears=None, reset=0):
    """Several sources: an ack for one source never touches another source's pending (IRQ-D05)."""
    clears = clears or {}
    return {name: step(spec, pendings[name], events[name], prev_events[name], masks[name], clears.get(name, 0), reset)
            for name, spec in specs.items()}
