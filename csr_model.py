"""CSR field semantics (L08 / REM, docs/37 §2, §3, §8.2, §8.5). CANDIDATE contract: docs/37 §8 is an unadopted extension
proposal, so this module is a library plus a read-only CLI check and adds no schema/OpenAPI type.

Nothing is inferred: unspecified bits are not 'reserved', an unknown reset is not 0, an unknown access type updates
nothing, and a SW-clear x HW-set race without an explicit priority is reported as `undefined` instead of picking a winner.
Every result carries the `anchorRef`/`span` the caller attached to the field so a finding returns to its source text.
"""

ACCESS = ("RO", "RW", "WO", "W1C", "W1S", "RC")
PRIORITIES = (None, "hw_set", "sw_clear")


def _field_label(field):
    return {key: field[key] for key in ("name", "anchorRef", "span") if key in field}


def check_register(width, fields):
    """Structural findings: bad range, overlap (a declared alias is legal), unspecified bits, unknown access/reset."""
    findings, seen = [], []
    if type(width) is not int or not 1 <= width <= 1024:
        return [dict(code="BAD_WIDTH", message="register width must be 1..1024")]
    for field in fields:
        lsb, msb = field.get("lsb"), field.get("msb")
        label = _field_label(field)
        if type(lsb) is not int or type(msb) is not int or lsb < 0 or msb < lsb:
            findings.append(dict(code="BAD_RANGE", **label))
            continue
        if msb >= width:
            findings.append(dict(code="OUT_OF_RANGE", **label, width=width))
        if field.get("access") not in ACCESS:
            findings.append(dict(code="UNKNOWN_ACCESS", **label, access=field.get("access")))
        if "reset" not in field or field["reset"] is None:
            findings.append(dict(code="RESET_UNKNOWN", **label))          # unknown is not zero
        elif type(field["reset"]) is not int or not 0 <= field["reset"] < 1 << (msb - lsb + 1):
            findings.append(dict(code="RESET_OUT_OF_RANGE", **label))
        for other in seen:
            if lsb <= other["msb"] and other["lsb"] <= msb:
                alias = field.get("aliasOf") == other["name"] or other.get("aliasOf") == field["name"]
                findings.append(dict(code="DECLARED_ALIAS" if alias else "OVERLAP", **label, other=other["name"]))
        seen.append(dict(field))
    covered = set()
    for field in fields:
        if type(field.get("lsb")) is int and type(field.get("msb")) is int and 0 <= field["lsb"] <= field["msb"]:
            covered.update(range(field["lsb"], min(field["msb"], width - 1) + 1))
    gaps = [bit for bit in range(width) if bit not in covered]
    if gaps:
        findings.append(dict(code="UNSPECIFIED_BITS", bits=gaps))       # never relabelled 'reserved'
    return findings


def _lane_mask(width, byte_enable):
    if byte_enable is None:
        return (1 << width) - 1
    mask = 0
    for lane in range((width + 7) // 8):
        if byte_enable >> lane & 1:
            mask |= 0xFF << (8 * lane)
    return mask & ((1 << width) - 1)


def sw_write(width, fields, old, data, byte_enable=None):
    """Next value of each field for one ACCEPTED SW write; only bits of enabled byte lanes can change."""
    lanes = _lane_mask(width, byte_enable)
    result = []
    for field in fields:
        lsb, msb = field["lsb"], field["msb"]
        mask = ((1 << (msb - lsb + 1)) - 1) << lsb
        effective = mask & lanes
        before = old & mask
        access = field.get("access")
        if access not in ACCESS:
            after, status = None, "unknown"
        elif access in ("RO", "RC") or not effective:
            after, status = before, "held"
        elif access in ("RW", "WO"):
            after, status = (before & ~effective) | (data & effective), "updated"
        elif access == "W1C":
            after, status = before & ~(data & effective), "updated"
        else:                                                           # W1S
            after, status = before | (data & effective), "updated"
        result.append(dict(_field_label(field), access=access, status=status,
                           old=before >> lsb, next=None if after is None else after >> lsb))
    return result


def sw_hw_race(old_bit, sw_clear, hw_set, priority=None):
    """One W1C bit: SW clear and HW set in the same edge, both evaluated from the same pre-state."""
    if priority not in PRIORITIES:
        raise ValueError("priority must be hw_set, sw_clear or None")
    old_bit = 1 if old_bit else 0
    if sw_clear and hw_set:
        if priority is None:
            return dict(status="undefined", next=None, reason="priority not specified")
        return dict(status="resolved", next=1 if priority == "hw_set" else 0, priority=priority)
    if hw_set:
        return dict(status="resolved", next=1)
    if sw_clear:
        return dict(status="resolved", next=0)
    return dict(status="resolved", next=old_bit)
