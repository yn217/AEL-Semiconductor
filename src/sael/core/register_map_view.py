"""Register-map view model (docs/37 §4, §8.4). CANDIDATE contract: no schema/OpenAPI type is added; formal types/API need review.

Core decides everything (address table -> MSB-left bit band -> field rules -> RTL/RAL/FW/spec links); the viewer only draws it.
Nothing is inferred: missing fields stay `unspecified` (never 'reserved'), absent links are `unknown`, and the RAL mirror
value and the actual value are kept apart and are never copied into each other.
"""
import csr_model

LINK_KINDS = ("rtl", "ral", "fw", "spec")
MAX_ADDRESS_ROWS = 4096


def _int(v):
    return type(v) is int


def _link_state(register, kind):
    refs = (register.get("links") or {}).get(kind)
    targets = []
    for ref in refs if isinstance(refs, list) else []:
        if isinstance(ref, str) and ref:
            targets.append(dict(artifactRef=ref))
        elif isinstance(ref, dict) and isinstance(ref.get("artifactRef"), str) and ref["artifactRef"]:
            start, end = ref.get("startLine"), ref.get("endLine")
            if _int(start) and _int(end) and 1 <= start <= end:
                targets.append(dict(artifactRef=ref["artifactRef"], startLine=start, endLine=end))
    return dict(status="linked" if targets else "unknown", refs=[t["artifactRef"] for t in targets], targets=targets)


def _valid_range(f):
    # Register widths are limited to 1024 bits. Never allocate a mask from an
    # untrusted out-of-range field before the structural checker reports it.
    return _int(f.get("lsb")) and _int(f.get("msb")) and 0 <= f["lsb"] <= f["msb"] < 1024


def _reset(field):
    if not _valid_range(field):
        return dict(known="unknown", value=None)
    full = (1 << (field["msb"] - field["lsb"] + 1)) - 1
    mask, value = field.get("resetKnownMask"), field.get("resetValue")
    if not _int(mask) or not _int(value) or not 0 <= mask <= full or not 0 <= value <= full:
        return dict(known="unknown", value=None)
    if mask == full:
        return dict(known="full", value=value)
    return dict(known="none" if mask == 0 else "partial", value=None, knownMask=mask)


def _band(width, fields):
    """Cells from bit width-1 (left) down to bit 0 (right); uncovered bits are `unspecified`, overlaps are `conflict`."""
    owner = {}
    for f in fields:
        if _valid_range(f) and f["msb"] < width:
            for bit in range(f["lsb"], f["msb"] + 1):
                owner.setdefault(bit, []).append(f["name"])
    cells, bit = [], width - 1
    while bit >= 0:
        names = owner.get(bit)
        kind = "unspecified" if not names else "conflict" if len(names) > 1 else "field"
        key = tuple(names or ())
        end = bit
        while end - 1 >= 0 and tuple(owner.get(end - 1) or ()) == key:
            end -= 1
        cells.append(dict(kind=kind, msb=bit, lsb=end, width=bit - end + 1, fields=list(key)))
        bit = end - 1
    return cells


def _checked_reset(field):
    value, mask = field.get("resetValue"), field.get("resetKnownMask")
    if _valid_range(field) and _int(value) and _int(mask) and mask == (1 << (field["msb"] - field["lsb"] + 1)) - 1:
        return value
    return None


def _register(reg):
    width = reg.get("widthBits")
    fields = [f for f in reg.get("fields") or [] if isinstance(f, dict)]
    prepared = [dict(f, reset=_checked_reset(f)) for f in fields]
    findings = csr_model.check_register(width, prepared)
    out_fields = [dict(name=f.get("name"), lsb=f.get("lsb"), msb=f.get("msb"),
                       width=f["msb"] - f["lsb"] + 1 if _valid_range(f) else None,
                       access=f.get("access") if f.get("access") in csr_model.ACCESS else "unknown",
                       reset=_reset(f), anchorRef=f.get("anchorRef"),
                       links={k: _link_state(f if "links" in f else reg, k) for k in LINK_KINDS},
                       linkScope="field" if "links" in f else "register") for f in prepared]
    mirror = reg.get("mirror") if isinstance(reg.get("mirror"), dict) else {}
    actual = reg.get("actual") if isinstance(reg.get("actual"), dict) else {}
    mv = mirror.get("value") if _int(mirror.get("value")) else None
    av = actual.get("value") if _int(actual.get("value")) else None
    return dict(id=reg.get("id"), name=reg.get("name"), widthBits=width, findings=findings, fields=out_fields,
                band=_band(width, out_fields) if 1 <= width <= 1024 else [],
                links={k: _link_state(reg, k) for k in LINK_KINDS},
                values=dict(mirror=dict(value=mv, known=mv is not None),
                            actual=dict(value=av, known=av is not None),
                            match=None if mv is None or av is None else mv == av))


def view_for(root, profile=None, radix="hex", snapshot=None):
    """Recorded candidate block under root/block.json -> view. None when unreadable (never an empty ok)."""
    import json
    from pathlib import Path
    try:
        block = json.loads((Path(root) / "block.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(block, dict):
        return None
    view = build_register_map_view(block, profile=profile, radix=radix, snapshot=snapshot)
    view["fixtureId"] = block.get("fixtureId")
    view["provenance"] = block.get("provenance", "unspecified")
    return view


def build_register_map_view(block, profile=None, radix="hex", snapshot=None):
    if radix not in ("hex", "dec"):
        raise ValueError("radix must be hex or dec")
    if not isinstance(block, dict) or not _int(block.get("baseBytes")) or block["baseBytes"] < 0:
        return dict(status="invalid", reason="baseBytes must be a non-negative integer", rows=[], registers={})
    if profile is not None and block.get("profile") != profile:
        return dict(status="profile_mismatch", reason=f"block profile {block.get('profile')!r} != requested {profile!r}",
                    blockId=block.get("id"), rows=[], registers={})
    if snapshot is not None and block.get("snapshot") != snapshot:
        return dict(status="snapshot_mismatch", reason=f"block snapshot {block.get('snapshot')!r} != requested {snapshot!r}",
                    blockId=block.get("id"), rows=[], registers={})
    regs = [r for r in block.get("registers") or [] if isinstance(r, dict)]
    rows, registers, diagnostics, spans = [], {}, [], []
    for reg in regs:
        count, stride, off, width = reg.get("count"), reg.get("strideBytes"), reg.get("offsetBytes"), reg.get("widthBits")
        if not (_int(off) and off >= 0 and _int(width) and 1 <= width <= 1024 and _int(count) and count >= 1
                and isinstance(reg.get("id"), str)):
            diagnostics.append(dict(code="BAD_REGISTER", registerId=reg.get("id")))
            continue
        if count > 1 and not (_int(stride) and stride > 0):
            diagnostics.append(dict(code="STRIDE_UNKNOWN", registerId=reg["id"]))
            continue
        size = (width + 7) // 8
        if reg["id"] in registers:
            diagnostics.append(dict(code="DUPLICATE_REGISTER_ID", registerId=reg["id"]))
            continue
        if count > 1 and stride < size:
            diagnostics.append(dict(code="ARRAY_ADDRESS_OVERLAP", registerId=reg["id"]))
        if count > MAX_ADDRESS_ROWS - len(rows):
            diagnostics.append(dict(code="ADDRESS_ROW_LIMIT", registerId=reg["id"], count=count))
            continue
        registers[reg["id"]] = _register(reg)
        for i in range(count):
            addr = block["baseBytes"] + off + i * (stride or 0)
            rows.append(dict(registerId=reg["id"], index=i, name=reg.get("name") if count == 1 else f"{reg.get('name')}[{i}]",
                             address=addr, addressText=f"0x{addr:X}" if radix == "hex" else str(addr), sizeBytes=size))
            for oid, ostart, oend in spans:
                if oid != reg["id"] and addr < oend and ostart < addr + size:
                    alias = reg.get("aliasRef") == oid or any(r.get("id") == oid and r.get("aliasRef") == reg["id"] for r in regs)
                    if not alias:
                        code = "ADDRESS_OVERLAP"
                    elif (ostart, oend) == (addr, addr + size):
                        code = "DECLARED_ALIAS"
                    else:
                        code = "ALIAS_RANGE_MISMATCH"
                    diagnostics.append(dict(code=code, registerId=reg["id"], other=oid))
            spans.append((reg["id"], addr, addr + size))
    rows.sort(key=lambda r: (r["address"], r["registerId"]))
    return dict(status="ok", complete=not any(d["code"] == "ADDRESS_ROW_LIMIT" for d in diagnostics),
                blockId=block.get("id"), snapshot=block.get("snapshot"), profile=block.get("profile"),
                addressUnit="byte", radix=radix, rows=rows, registers=registers, diagnostics=diagnostics)
