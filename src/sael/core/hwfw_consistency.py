"""HW/FW register access consistency (EXT-119, docs/hw-fw-consistency-contract.md §3,§4,§8,§9). CANDIDATE, adopted
for this issue only: a static comparison of two declared register descriptions (HW spec side vs FW header side) over fixed
fixtures. It parses no FW source, runs nothing, adds no schema/API, and never says the RTL behaves as declared.

Statuses: match_scoped / diff_candidate / gap_candidate / unknown. A missing or non-integer value is `unknown`
(never defaulted to 0 or 'reserved'); a register on only one side is `gap_candidate`.
"""

ACCESS = ("RO", "RW", "WO", "W1C", "W1S", "RC")


def _int(value):
    return type(value) is int and value >= 0


def _finding(kind, status, ref, expected=None, observed=None, reason=None):
    return dict(kind=kind, status=status, ref=ref, expected=expected, observed=observed, reason=reason,
                limitations="static declaration comparison; not RTL behaviour, not FW execution")


def _compare_value(kind, ref, hw, fw, valid):
    if hw is None or fw is None or not valid(hw) or not valid(fw):
        return _finding(kind, "unknown", ref, hw, fw, "value missing or invalid on at least one side")
    if hw == fw:
        return _finding(kind, "match_scoped", ref, hw, fw)
    return _finding(kind, "diff_candidate", ref, hw, fw, "HW and FW declarations differ")


def _by_name(items, label):
    if not isinstance(items, list):
        raise ValueError(label + " must be a list")
    result = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            raise ValueError(label + " requires named entries")
        if item["name"] in result:
            raise ValueError(label + " contains duplicate name " + item["name"])
        result[item["name"]] = item
    return result


def _with_refs(finding, hw, fw):
    for key, item in (("hwRefs", hw), ("fwRefs", fw)):
        refs = (item or {}).get("sourceRefs", [])
        if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
            raise ValueError("Source references must be strings")
        finding[key] = list(refs)
    return finding


def compare_registers(hw_regs, fw_regs):
    """Compare address, per-field range/access (RW/W1C/...) and reset value. Registers pair by name, fields by name."""
    findings = []
    hw = _by_name(hw_regs, "HW registers")
    fw = _by_name(fw_regs, "FW registers")
    for name in sorted(set(hw) | set(fw)):
        if name not in fw or name not in hw:
            side = "HW" if name in hw else "FW"
            findings.append(_with_refs(_finding("register", "gap_candidate", name, reason=f"declared only on {side} side"),
                                       hw.get(name), fw.get(name)))
            continue
        findings.append(_with_refs(_compare_value("address", name, hw[name].get("address"), fw[name].get("address"), _int),
                                   hw[name], fw[name]))
        hf = _by_name(hw[name].get("fields", []), "HW fields")
        ff = _by_name(fw[name].get("fields", []), "FW fields")
        for fname in sorted(set(hf) | set(ff)):
            ref = f"{name}.{fname}"
            if fname not in hf or fname not in ff:
                side = "HW" if fname in hf else "FW"
                findings.append(_with_refs(_finding("field", "gap_candidate", ref, reason=f"declared only on {side} side"),
                                           hf.get(fname), ff.get(fname)))
                continue
            a, b = hf[fname], ff[fname]
            findings.append(_with_refs(_compare_value("range", ref, (a.get("lsb"), a.get("msb")), (b.get("lsb"), b.get("msb")),
                                           lambda v: _int(v[0]) and _int(v[1]) and v[0] <= v[1]), a, b))
            findings.append(_with_refs(_compare_value("access", ref, a.get("access"), b.get("access"), lambda v: v in ACCESS), a, b))
            findings.append(_with_refs(_compare_value("reset", ref, a.get("reset"), b.get("reset"), _int), a, b))
    return findings


def w1c_rmw_hazards(fields, old, data, intended):
    """FW read-modify-write: `data` is written back. A W1C bit set in both `old` and `data` clears; those whose field
    is not in `intended` are unintended clears. Candidate only: the intent is declared by the caller."""
    if not _int(old) or not _int(data):
        raise ValueError("RMW values must be nonnegative integers")
    hazards = []
    for f in fields:
        if f.get("access") != "W1C" or not (_int(f.get("lsb")) and _int(f.get("msb")) and f["lsb"] <= f["msb"]):
            continue
        # Inspect the lowest set bit after shifting. An enormous declared
        # range must not allocate an equally enormous mask.
        bits = (old & data) >> f["lsb"]
        hit = bits and (bits & -bits).bit_length() <= f["msb"] - f["lsb"] + 1
        if hit and f["name"] not in intended:
            hazards.append(_finding("w1c_rmw", "diff_candidate", f["name"], expected="held", observed="cleared",
                                    reason="RMW writes back a set W1C bit that was not the intended target"))
    return hazards


def w1c_rmw_conditions(fields, old, data, intended_mask, width_bits, byte_enable,
                       accepted, hw_set_mask, set_priority=None):
    """Evaluate declared W1C bus conditions; unknown inputs never imply a clear."""
    if not _int(width_bits) or not 1 <= width_bits <= 4096:
        raise ValueError("widthBits must be between 1 and 4096")
    limit = (1 << width_bits) - 1
    values = (old, data, intended_mask, hw_set_mask)
    if any(v is not None and (not _int(v) or v > limit) for v in values):
        raise ValueError("RMW value outside access width")
    if byte_enable is not None and (not _int(byte_enable) or byte_enable.bit_length() > (width_bits + 7) // 8):
        raise ValueError("byte enable outside access width")
    if accepted is not None and type(accepted) is not bool:
        raise ValueError("accepted must be boolean or null")
    findings = []
    for field in fields:
        if field.get("access") != "W1C":
            continue
        name, lo, hi = field["name"], field.get("lsb"), field.get("msb")
        if not (_int(lo) and _int(hi) and lo <= hi < width_bits):
            findings.append(_finding("w1c_rmw", "unknown", name, reason="field range unresolved or outside width"))
            continue
        if accepted is False:
            findings.append(_finding("w1c_rmw", "match_scoped", name, reason="write not accepted"))
            continue
        if any(v is None for v in (*values, byte_enable, accepted)):
            findings.append(_finding("w1c_rmw", "unknown", name, reason="bus or intent conditions unresolved"))
            continue
        enabled = sum(0xff << (8 * lane) for lane in range((width_bits + 7) // 8)
                      if byte_enable & (1 << lane)) & limit
        field_mask = ((1 << (hi - lo + 1)) - 1) << lo
        clear = old & data & enabled & field_mask
        overlap = clear & hw_set_mask
        if overlap and set_priority not in ("set", "clear"):
            findings.append(_finding("w1c_rmw", "unknown", name, observed=overlap,
                                     reason="simultaneous hardware set priority unresolved"))
            continue
        effective = clear & ~hw_set_mask if set_priority == "set" else clear
        unintended = effective & ~intended_mask
        findings.append(_finding("w1c_rmw", "diff_candidate" if unintended else "match_scoped",
                                 name, expected=intended_mask & field_mask, observed=unintended,
                                 reason="unintended clear mask" if unintended else "no unintended clear"))
    by_name = _by_name(fields, "RMW fields")
    for finding in findings:
        _with_refs(finding, by_name[finding["ref"]], None)
    return findings
