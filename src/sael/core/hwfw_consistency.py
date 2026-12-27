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
