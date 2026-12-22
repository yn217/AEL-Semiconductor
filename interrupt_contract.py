"""Interrupt analysis rules (docs/45 §9.2, IRQ-D01..D05). CANDIDATE contract: docs/45 §9 is an unadopted extension
proposal, so this is a library only and adds no schema/OpenAPI type.

raw event / pending / mask / IRQ / ack are separate observations. Any rule the source spec does not state
(mask stage, clear x set priority, level re-notify, reset value, multi-source priority, polarity, trigger kind)
yields UNKNOWN; nothing is guessed from RTL. CSR details are delegated to csr_model (docs/37), CDC to docs/40 references.
"""
UNKNOWN = "unknown"
TRIGGERS = ("edge", "level")
POLARITIES = ("high", "low")
MASK_STAGES = ("pending_gate", "notify_gate")      # mask suppresses pending generation / only the IRQ notification
CLEAR_SET = ("hw_set", "sw_clear")
LEVEL_RENOTIFY = ("re_pend", "stay_clear")        # level still asserted after clear: pends again / stays cleared


def _bit(value, name):
    if value not in (0, 1) or isinstance(value, bool):
        raise ValueError(f"{name} must be 0 or 1")
    return value


def check_source(spec, csr_field=None, destination_domain=None):
    """Findings for rules the spec leaves undefined, plus CSR (37) / CDC (40) cross references."""
    f = []
    for key, allowed, code in (("triggerKind", TRIGGERS, "TRIGGER_UNKNOWN"), ("polarity", POLARITIES, "POLARITY_UNKNOWN"),
                               ("maskStage", MASK_STAGES, "MASK_STAGE_UNKNOWN"), ("clearSetPriority", CLEAR_SET, "CLEAR_SET_PRIORITY_UNKNOWN")):
        if spec.get(key) is not None and spec[key] not in allowed:
            raise ValueError(f"{key} must be one of {allowed}")
        if spec.get(key) is None:
            f.append(dict(code=code))
    if spec.get("triggerKind") == "level" and spec.get("levelRenotify") not in LEVEL_RENOTIFY:
        f.append(dict(code="LEVEL_RENOTIFY_UNKNOWN"))
    if spec.get("resetPending") not in (0, 1):
        f.append(dict(code="RESET_PENDING_UNKNOWN"))
    for item in f:
        item["status"] = UNKNOWN
    if csr_field is not None:
        if csr_field.get("access") != "W1C" and spec.get("clearRule") == "sw_w1c":
            f.append(dict(code="CSR_ACCESS_MISMATCH", access=csr_field.get("access")))
        if csr_field.get("reset") is not None and spec.get("resetPending") in (0, 1) and csr_field["reset"] != spec["resetPending"]:
            f.append(dict(code="CSR_RESET_MISMATCH", csr=csr_field["reset"], source=spec["resetPending"]))
    if destination_domain is not None and spec.get("domainRef") != destination_domain and not spec.get("domainCrossingRef"):
        f.append(dict(code="CDC_CROSSING_UNREFERENCED", source=spec.get("domainRef"), destination=destination_domain))
    return f


def _active(spec, event):
    polarity = spec.get("polarity")
    if polarity is None:
        return UNKNOWN
    return int(event == (1 if polarity == "high" else 0))


def step(spec, pending, event, prev_event, mask, clear=0, reset=0):
    """One cycle of one source. Returns separate rawEvent/pending/mask/irq/ack observations (values 0, 1 or UNKNOWN)."""
    for name, v in (("pending", pending), ("event", event), ("prev_event", prev_event), ("mask", mask),
                    ("clear", clear), ("reset", reset)):
        _bit(v, name)
    if reset:
        nxt = spec["resetPending"] if spec.get("resetPending") in (0, 1) else UNKNOWN
    else:
        nxt = _next_pending(spec, pending, event, prev_event, mask, clear)
    return dict(rawEvent=event, pending=nxt, mask=mask, irq=_irq(spec, nxt, mask), ack=clear)


def _next_pending(spec, pending, event, prev_event, mask, clear):
    active = _active(spec, event)
    trigger = spec.get("triggerKind")
    if trigger is None or active == UNKNOWN:
        return UNKNOWN
    if trigger == "edge":
        raised = int(active == 1 and _active(spec, prev_event) == 0)
    else:
        raised = active
    if raised and mask:
        stage = spec.get("maskStage")
        if stage is None:
            return UNKNOWN
        if stage == "pending_gate":
            raised = 0
    if trigger == "level" and clear and raised:
        renotify = spec.get("levelRenotify")
        if renotify is None:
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


def arbitrate(pendings, order=None):
    """Winner among simultaneously pending sources; unknown unless the spec supplies an order covering them all."""
    if any(v == UNKNOWN for v in pendings.values()):
        return dict(status=UNKNOWN, reason="PENDING_UNKNOWN")
    active = [name for name, v in pendings.items() if v == 1]
    if len(active) <= 1:
        return dict(status="determined", winner=active[0] if active else None)
    if order is None or any(name not in order for name in active):
        return dict(status=UNKNOWN, reason="PRIORITY_UNDEFINED", candidates=active)
    return dict(status="determined", winner=min(active, key=order.index))


def step_all(specs, pendings, events, prev_events, masks, clears=None, reset=0):
    """Several sources: an ack for one source never touches another source's pending (IRQ-D05)."""
    clears = clears or {}
    return {name: step(spec, pendings[name], events[name], prev_events[name], masks[name], clears.get(name, 0), reset)
            for name, spec in specs.items()}
