"""CSR field semantics (L08 / REM, docs/37 §2, §3, §8.2, §8.5). CANDIDATE contract: docs/37 §8 is an unadopted extension
proposal, so this module is a library plus a read-only CLI check and adds no schema/OpenAPI type.

Nothing is inferred: unspecified bits are not 'reserved', an unknown reset is not 0, an unknown access type updates
nothing, and a SW-clear x HW-set race without an explicit priority is reported as `undefined` instead of picking a winner.
Every result carries the `anchorRef`/`span` the caller attached to the field so a finding returns to its source text.
"""

ACCESS = ("RO", "RW", "WO", "W1C", "W1S", "RC")
PRIORITIES = (None, "hw_set", "sw_clear")


def _field_label(field):
    return {key: field[key] for key in ("name", "anchorRef", "span", "rtlAnchorRef", "rtlSpan") if key in field}


def _is_int(value):
    return type(value) is int


def _reset_bits(field, width):
    """Return the stated value and known mask; legacy reset is a fully known value."""
    full = (1 << width) - 1
    if 'resetValue' in field or 'resetKnownMask' in field:
        value, mask = field.get('resetValue'), field.get('resetKnownMask')
    else:
        value = field.get('reset')
        mask = full if value is not None else 0
    valid = (value is None or _is_int(value) and 0 <= value <= full) and (
        mask is None or _is_int(mask) and 0 <= mask <= full)
    return value, (mask if valid and value is not None and mask is not None else 0), valid


def check_register(width, fields):
    """Structural findings: bad range, overlap (a declared alias is legal), unspecified bits, unknown access/reset."""
    findings, seen, names = [], [], {}
    if not _is_int(width) or not 1 <= width <= 1024:
        return [dict(code="BAD_WIDTH", message="register width must be 1..1024")]
    for field in fields:
        if "name" not in field or not isinstance(field["name"], str) or not field["name"]:
            findings.append(dict(code="MISSING_NAME", **{k: field[k] for k in ("anchorRef", "span") if k in field}))
            field = dict(field, name=None)
        elif field["name"] in names:
            findings.append(dict(code="DUPLICATE_NAME", **_field_label(field)))
        names[field["name"]] = field
        lsb, msb = field.get("lsb"), field.get("msb")
        label = _field_label(field)
        if type(lsb) is not int or type(msb) is not int or lsb < 0 or msb < lsb:
            findings.append(dict(code="BAD_RANGE", **label))
            continue
        if msb >= width:
            findings.append(dict(code="OUT_OF_RANGE", **label, width=width))
            continue
        if field.get("access") not in ACCESS:
            findings.append(dict(code="UNKNOWN_ACCESS", **label, access=field.get("access")))
        value, mask, valid = _reset_bits(field, msb - lsb + 1)
        if not valid:
            findings.append(dict(code="RESET_OUT_OF_RANGE", **label))
        elif not mask:
            findings.append(dict(code="RESET_UNKNOWN", **label))
        elif mask != (1 << (msb - lsb + 1)) - 1:
            findings.append(dict(code="RESET_PARTIAL", knownMask=mask, **label))
        for other in seen:
            if lsb <= other["msb"] and other["lsb"] <= msb:
                declared = (field.get("aliasOf") is not None and field.get("aliasOf") == other["name"]) or \
                           (other.get("aliasOf") is not None and other.get("aliasOf") == field["name"])
                if declared and (lsb, msb) != (other["lsb"], other["msb"]):
                    findings.append(dict(code="ALIAS_RANGE_MISMATCH", **label, other=other["name"]))
                else:
                    findings.append(dict(code="DECLARED_ALIAS" if declared else "OVERLAP", **label, other=other["name"]))
        seen.append(dict(field))
    for field in fields:
        target = field.get("aliasOf")
        if target is not None and (not isinstance(target, str) or target not in names):
            findings.append(dict(code="ALIAS_TARGET_MISSING", **_field_label(field), aliasOf=target))
    covered = set()
    for field in fields:
        if type(field.get("lsb")) is int and type(field.get("msb")) is int and 0 <= field["lsb"] <= field["msb"]:
            covered.update(range(field["lsb"], min(field["msb"], width - 1) + 1))
    gaps = [bit for bit in range(width) if bit not in covered]
    if gaps:
        findings.append(dict(code="UNSPECIFIED_BITS", bits=gaps))       # never relabelled 'reserved'
    return findings


def check_address_map(blocks):
    """Register address findings: bad range, overlap (a declared aliasRef at the same range is legal), missing alias target."""
    findings, seen, names = [], [], {b.get("name") for b in blocks}
    for block in blocks:
        offset, bits = block.get("offsetBytes"), block.get("widthBits")
        label = _field_label(block)
        if not _is_int(offset) or offset < 0 or not _is_int(bits) or bits < 1:
            findings.append(dict(code="BAD_RANGE", **label))
            continue
        end = offset + (bits + 7) // 8 - 1
        target = block.get("aliasRef")
        if target is not None and target not in names:
            findings.append(dict(code="ALIAS_TARGET_MISSING", **label, aliasRef=target))
        for other in seen:
            if offset <= other["end"] and other["offset"] <= end:
                declared = (target is not None and target == other["name"]) or other["aliasRef"] == block.get("name") and other["aliasRef"] is not None
                if declared and (offset, end) != (other["offset"], other["end"]):
                    findings.append(dict(code="ALIAS_RANGE_MISMATCH", **label, other=other["name"]))
                else:
                    findings.append(dict(code="DECLARED_ALIAS" if declared else "OVERLAP", **label, other=other["name"]))
        seen.append(dict(name=block.get("name"), offset=offset, end=end, aliasRef=target))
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
    if not _is_int(width) or not 1 <= width <= 1024:
        raise ValueError("register width must be 1..1024")
    full = (1 << width) - 1
    for name, value in (("old", old), ("data", data)):
        if not _is_int(value) or not 0 <= value <= full:
            raise ValueError(f"{name} must be an integer within the register width")
    if byte_enable is not None and (not _is_int(byte_enable) or not 0 <= byte_enable < 1 << ((width + 7) // 8)):
        raise ValueError("byte_enable must be a non-negative integer with one bit per byte lane")
    for field in fields:
        if not (_is_int(field.get("lsb")) and _is_int(field.get("msb")) and 0 <= field["lsb"] <= field["msb"] < width):
            raise ValueError("every field needs 0 <= lsb <= msb < width; run check_register first")
    lanes = _lane_mask(width, byte_enable)
    result = []
    for field in fields:
        lsb, msb = field["lsb"], field["msb"]
        mask = ((1 << (msb - lsb + 1)) - 1) << lsb
        effective = mask & lanes
        before = old & mask
        access = field.get("access")
        if not effective:
            after, status = before, "held"
        elif access not in ACCESS:
            after, status = None, "unknown"
        elif access in ("RO", "RC") or not effective:
            after, status = before, "held"
        elif access in ("RW", "WO"):
            after, status = (before & ~effective) | (data & effective), "updated"
        elif access == "W1C":
            after, status = (before & ~(data & effective), "updated") if data & effective else (before, "held")
        else:                                                           # W1S
            after, status = (before | (data & effective), "updated") if data & effective else (before, "held")
        result.append(dict(_field_label(field), access=access, status=status,
                           old=before >> lsb, next=None if after is None else after >> lsb))
    return result


def sw_hw_race(old_bit, sw_clear, hw_set, priority=None):
    """One W1C bit: SW clear and HW set in the same edge, both evaluated from the same pre-state."""
    if priority not in PRIORITIES:
        raise ValueError("priority must be hw_set, sw_clear or None")
    if not all(type(v) is bool or v in (0, 1) and type(v) is int for v in (old_bit, sw_clear, hw_set)):
        raise ValueError("old_bit, sw_clear and hw_set must be 0/1 or bool")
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


def field_width(field):
    """msb-lsb+1, or None when the range is not a valid integer pair."""
    lsb, msb = field.get("lsb"), field.get("msb")
    if type(lsb) is not int or type(msb) is not int or lsb < 0 or msb < lsb:
        return None
    return msb - lsb + 1


def array_address(base, offset, stride, count, index):
    """base+offset+index*stride; unknown (not a guess) when stride is unspecified for a multi-element array."""
    for name, value in (("base", base), ("offset", offset), ("count", count), ("index", index)):
        if not _is_int(value) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    if count < 1 or index >= count:
        raise ValueError("index must satisfy 0 <= index < count")
    if stride is None:
        if count == 1:
            return dict(status="resolved", address=base + offset)
        return dict(status="unknown", address=None, reason="stride not specified")
    if not _is_int(stride) or stride < 0:
        raise ValueError("stride must be a non-negative integer or None")
    return dict(status="resolved", address=base + offset + index * stride)


def check_register_arrays(base, registers, element_budget=1024):
    """Expand explicitly declared byte-addressed arrays and check their occupied ranges.

    Unknown geometry and a budget stop remain visible. Call separately for each
    profile; the caller supplies its resolved base and register geometry.
    """
    if not _is_int(element_budget) or element_budget < 1:
        raise ValueError("element_budget must be a positive integer")
    if not _is_int(base) or base < 0:
        return dict(status="unknown", elements=[], findings=[dict(code="BASE_UNKNOWN")], remaining=None)
    elements, findings, remaining = [], [], 0
    unknown_aliases = set()
    for reg in registers:
        name, offset, width = reg.get("name"), reg.get("offsetBytes"), reg.get("widthBits")
        count, stride = reg.get("count"), reg.get("strideBytes")
        if (not isinstance(name, str) or not name or not _is_int(offset) or offset < 0
                or not _is_int(width) or width < 1 or not _is_int(count) or count < 1
                or (count > 1 and (not _is_int(stride) or stride < 0))):
            findings.append(dict(code="ARRAY_GEOMETRY_UNKNOWN", name=name))
            remaining = None
            continue
        take = min(count, element_budget - len(elements))
        alias = reg.get("aliasRef")
        if alias is not None and count != 1:
            findings.append(dict(code="ARRAY_ALIAS_UNRESOLVED", name=name))
            unknown_aliases.update("%s[%d]" % (name, i) for i in range(take))
            alias = None
        for index in range(take):
            address = array_address(base, offset, stride, count, index)["address"]
            elements.append(dict(name=name if count == 1 else "%s[%d]" % (name, index),
                                 offsetBytes=address, widthBits=width, aliasRef=alias))
        if take < count and remaining is not None:
            remaining += count - take
    for finding in check_address_map(elements):
        if finding["code"] == "OVERLAP" and (finding.get("name") in unknown_aliases or finding.get("other") in unknown_aliases):
            finding = dict(finding, code="ALIAS_OVERLAP_UNKNOWN")
        findings.append(finding)
    if remaining:
        findings.append(dict(code="ARRAY_BUDGET", remaining=remaining))
    incomplete = remaining is None or remaining > 0 or any(
        f["code"] in ("ARRAY_GEOMETRY_UNKNOWN", "ARRAY_ALIAS_UNRESOLVED") for f in findings)
    invalid = any(f["code"] in ("BAD_RANGE", "OVERLAP", "ALIAS_RANGE_MISMATCH", "ALIAS_TARGET_MISSING") for f in findings)
    return dict(status="invalid" if invalid else "partial" if incomplete else "resolved",
                complete=not incomplete, elements=elements, findings=findings, remaining=remaining)


UNSTATED_CLEAR_LABELS = ("unknown", "tbd", "undefined")


def rc_read(old, clear_at):
    """Read-to-clear: the read returns `old`; the clear point must be stated by the caller, else next is unknown."""
    if not _is_int(old) or old < 0:
        raise ValueError("old must be a non-negative integer")
    if clear_at is None or isinstance(clear_at, str) and clear_at.strip().lower() in UNSTATED_CLEAR_LABELS:
        return dict(status="unknown", returned=old, next=None, reason="clear timing not specified")
    if not isinstance(clear_at, str) or not clear_at.strip():
        raise ValueError("clear_at must be a non-empty label or None")
    return dict(status="resolved", returned=old, next=0, clearAt=clear_at)


def same_edge_update(width, field, old, sw=None, hw=None, reset=None, order=None):
    """One field, one edge: derive the SW/HW/reset next values from the SAME pre-state `old` (whole register value), then
    combine them. sw=dict(data, byte_enable=None) is an ACCEPTED write; hw=next field value or None; reset=True asserts
    reset. A reset without a known reset value, or an unknown access type, is `undefined`, never 0. No `order` => no winner."""
    lsb = field.get("lsb")
    if not _is_int(width) or not 1 <= width <= 1024 or not _is_int(old) or not 0 <= old < 1 << width \
            or not (_is_int(lsb) and _is_int(field.get("msb")) and 0 <= lsb <= field["msb"] < width):
        raise ValueError("width, old and the field range must be valid integers; run check_register first")
    proposals = {}
    if sw is not None:
        row = sw_write(width, [field], old, sw["data"], sw.get("byte_enable"))[0]
        if row["status"] == "unknown":
            return dict(status="undefined", next=None, display=None, sources=["sw"], reason="access type unknown")
        proposals["sw"] = row["next"] if row["status"] == "updated" else None
    if hw is not None:
        if not _is_int(hw) or hw < 0 or hw >= 1 << (field["msb"] - lsb + 1):
            raise ValueError("hw must be a non-negative integer within the field width")
        proposals["hw"] = hw
    if reset:
        field_width = field["msb"] - lsb + 1
        value, mask, valid = _reset_bits(field, field_width)
        if valid and 0 < mask < (1 << field_width) - 1:
            return dict(status="undefined", next=None, display=None, sources=sorted(proposals) + ["reset"],
                        reason="reset value partially known", resetKnownMask=mask, resetValue=value & mask)
        if not valid or mask != (1 << field_width) - 1:
            return dict(status="undefined", next=None, display=None, sources=sorted(proposals) + ["reset"],
                        reason="reset value unknown or outside field width")
        proposals["reset"] = value
    pre = (old >> lsb) & ((1 << (field["msb"] - lsb + 1)) - 1)
    result = concurrent_update(pre, proposals, order)
    return dict(result, pre=pre, display=result["next"] if result["status"] == "resolved" else None)


def concurrent_update(old, proposals, order=None):
    """Same-edge SW/HW/reset updates. `proposals` maps source -> next value computed from the SAME `old`
    (None = that source does not update). Distinct values without an explicit `order` (highest priority first) are undefined."""
    if not isinstance(proposals, dict):
        raise ValueError("proposals must be a dict of source -> next value or None")
    active = {k: v for k, v in proposals.items() if v is not None}
    for value in active.values():
        if not _is_int(value) or value < 0:
            raise ValueError("proposed values must be non-negative integers or None")
    if not active:
        return dict(status="resolved", next=old)
    if len(set(active.values())) == 1:
        return dict(status="resolved", next=next(iter(active.values())), sources=sorted(active))
    if order is None or len(order) != len(set(order)) or any(s not in order for s in active):
        return dict(status="undefined", next=None, sources=sorted(active),
                    reason="priority not specified" if order is None else "priority does not cover all sources")
    winner = next(s for s in order if s in active)
    return dict(status="resolved", next=active[winner], priority=winner)
