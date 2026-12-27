"""Read-only §8.2 CSR analysis projection over the existing CSR model."""
from . import csr_model


def preview_register(register, *, snapshot_id, profile_id, events=None, priority=None):
    """Analyze one scoped register. Priority evidence is supplied by the caller."""
    if not isinstance(register, dict) or not snapshot_id or not profile_id:
        return dict(status="unknown", reason="SCOPE_UNDEFINED")
    if (register.get("snapshotId"), register.get("profileId")) != (snapshot_id, profile_id):
        return dict(status="stale", reason="SCOPE_MISMATCH")
    width, fields = register.get("width"), register.get("fields")
    if not isinstance(fields, list) or not all(isinstance(f, dict) for f in fields):
        return dict(status="unknown", reason="FIELDS_UNDEFINED")
    findings = csr_model.check_register(width, fields)
    invalid = {"BAD_WIDTH", "BAD_RANGE", "OUT_OF_RANGE", "OVERLAP", "ALIAS_RANGE_MISMATCH",
               "ALIAS_TARGET_MISSING", "DUPLICATE_NAME", "MISSING_NAME", "RESET_OUT_OF_RANGE"}
    if any(f["code"] in invalid for f in findings):
        return dict(status="invalid", findings=findings, updates={})
    if events is not None and not isinstance(events, dict):
        return dict(status="unknown", reason="EVENTS_INVALID")
    events = events or {}
    order = None
    if (isinstance(priority, dict) and priority.get("reviewState") == "approved"
            and priority.get("anchorRef") and priority.get("snapshotId") == snapshot_id
            and priority.get("profileId") == profile_id and isinstance(priority.get("order"), list)
            and all(s in ("sw", "hw", "reset") for s in priority["order"])
            and len(set(priority["order"])) == len(priority["order"])):
        order = priority["order"]
    updates = {}
    for field in fields:
        name = field["name"]
        event = events.get(name, {})
        if not isinstance(event, dict):
            updates[name] = dict(status="undefined", next=None, reason="invalid event")
            continue
        sw = event.get("sw")
        if sw is not None and (not isinstance(sw, dict) or type(sw.get("accepted")) is not bool):
            updates[name] = dict(status="undefined", next=None, reason="write acceptance unknown")
            continue
        try:
            if event.get("reset") is not None and type(event["reset"]) is not bool:
                raise ValueError("invalid reset")
            write = None if sw is None or not sw["accepted"] else {
                "data": sw["data"], "byte_enable": sw.get("byte_enable")}
            updates[name] = csr_model.same_edge_update(width, field, register["old"], sw=write,
                hw=event.get("hw"), reset=event.get("reset"), order=order)
        except (KeyError, TypeError, ValueError):
            updates[name] = dict(status="undefined", next=None, reason="invalid update input")
    address = None
    if "array" in register:
        a = register["array"]
        try:
            address = csr_model.array_address(register["base"], a["offset"], a.get("stride"),
                                              a["count"], a["index"])
        except (KeyError, TypeError, ValueError):
            address = dict(status="unknown", address=None, reason="array geometry invalid")
    return dict(status="analyzed", findings=findings, updates=updates, address=address,
                snapshotId=snapshot_id, profileId=profile_id)


def preview_rc_read(field_value, clear_at=None):
    """Return the separate read-to-clear observation and its stated clear timing."""
    return csr_model.rc_read(field_value, clear_at)
