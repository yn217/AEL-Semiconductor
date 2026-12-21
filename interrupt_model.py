"""Interrupt route/event semantics (docs/45 §9.1, §9.2, §9.4, §9.5). CANDIDATE contract: no schema/OpenAPI type is added.

Nothing is inferred: a missing maskStage, clearRule or priority yields `unknown`/`undefined`, never a guessed value.
Every row carries the anchorRef/span of its source so the Viewer can jump back to the original text.
"""
import csr_model

TRIGGERS = ("edge", "level")
MASK_STAGES = ("pending", "notify")


def _label(record):
    return {k: record[k] for k in ("id", "anchorRef", "span") if k in record}


def route_view(sources, routes, csr_fields=(), destinations=()):
    """Source -> CSR -> destination rows. A dangling reference is `unknown` with the missing ref named."""
    src = {s.get("id"): s for s in sources}
    csr_by_id = {c.get("id"): c for c in csr_fields}
    dst = {d.get("id"): d for d in destinations}
    rows = []
    for route in routes:
        missing = []
        source = src.get(route.get("sourceRef"))
        if source is None:
            missing.append(dict(kind="source", ref=route.get("sourceRef")))
        dest = dst.get(route.get("destinationRef"))
        if dest is None:
            missing.append(dict(kind="destination", ref=route.get("destinationRef")))
        csr_ref = route.get("csrRef")
        csr = csr_by_id.get(csr_ref) if csr_ref is not None else None
        if csr_ref is not None and csr is None:
            missing.append(dict(kind="csr", ref=csr_ref))
        rows.append(dict(
            route=_label(route),
            source=_label(source) if source else None,
            csr=_label(csr) if csr else None,
            destination=_label(dest) if dest else None,
            status="unknown" if missing else "resolved",
            missing=missing,
            csrDeclared=csr_ref is not None,
        ))
    return rows


def observe(source, pending, mask, event, clear=False):
    """One step for one source. Returns raw/pending/mask/irq as separate observations (docs/45 §9.2)."""
    if source.get("triggerKind") not in TRIGGERS:
        return dict(status="unknown", reason="triggerKind", raw=bool(event), pending=None, mask=mask, irq=None)
    stage = source.get("maskStage")
    if stage not in MASK_STAGES:
        return dict(status="unknown", reason="maskStage", raw=bool(event), pending=None, mask=mask, irq=None)
    raw = bool(event)
    gen = raw and not (mask and stage == "pending")
    if clear and gen:
        race = csr_model.sw_hw_race(int(pending), True, True, source.get("priority"))
        if race["status"] == "undefined":
            return dict(status="undefined", reason="clear_set_priority", raw=raw, pending=None, mask=mask, irq=None)
        nxt = bool(race["next"])
    elif clear:
        nxt = False
    else:
        nxt = bool(pending) or gen
    return dict(status="ok", reason=None, raw=raw, pending=nxt, mask=mask, irq=nxt and not mask)


def level_renotify(source):
    """IRQ-D04: re-notification of a level source after clear is only defined when stated."""
    if source.get("triggerKind") != "level":
        return dict(status="not_applicable")
    rule = source.get("clearRule")
    if rule in ("renotify", "no_renotify"):
        return dict(status="defined", renotify=rule == "renotify")
    return dict(status="undefined", reason="level re-notification not specified")


def other_source_held(pendings, cleared_id):
    """IRQ-D05: clearing one source must keep other sources' pending bits."""
    return {k: (False if k == cleared_id else v) for k, v in pendings.items()}
