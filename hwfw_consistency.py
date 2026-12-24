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


def compare_registers(hw_regs, fw_regs):
    """Compare address, per-field range/access (RW/W1C/...) and reset value. Registers pair by name, fields by name."""
    findings = []
    hw = {r["name"]: r for r in hw_regs}
    fw = {r["name"]: r for r in fw_regs}
    for name in sorted(set(hw) | set(fw)):
        if name not in fw or name not in hw:
            side = "HW" if name in hw else "FW"
            findings.append(_finding("register", "gap_candidate", name, reason=f"declared only on {side} side"))
            continue
        findings.append(_compare_value("address", name, hw[name].get("address"), fw[name].get("address"), _int))
        hf = {f["name"]: f for f in hw[name].get("fields", [])}
        ff = {f["name"]: f for f in fw[name].get("fields", [])}
        for fname in sorted(set(hf) | set(ff)):
            ref = f"{name}.{fname}"
            if fname not in hf or fname not in ff:
                side = "HW" if fname in hf else "FW"
                findings.append(_finding("field", "gap_candidate", ref, reason=f"declared only on {side} side"))
                continue
            a, b = hf[fname], ff[fname]
            findings.append(_compare_value("range", ref, (a.get("lsb"), a.get("msb")), (b.get("lsb"), b.get("msb")),
                                           lambda v: _int(v[0]) and _int(v[1]) and v[0] <= v[1]))
            findings.append(_compare_value("access", ref, a.get("access"), b.get("access"), lambda v: v in ACCESS))
            findings.append(_compare_value("reset", ref, a.get("reset"), b.get("reset"), _int))
    return findings


def w1c_rmw_hazards(fields, old, data, intended):
    """FW read-modify-write: `data` is written back. A W1C bit set in both `old` and `data` clears; those whose field
    is not in `intended` are unintended clears. Candidate only: the intent is declared by the caller."""
    hazards = []
    for f in fields:
        if f.get("access") != "W1C" or not (_int(f.get("lsb")) and _int(f.get("msb")) and f["lsb"] <= f["msb"]):
            continue
        mask = ((1 << (f["msb"] - f["lsb"] + 1)) - 1) << f["lsb"]
        if old & data & mask and f["name"] not in intended:
            hazards.append(_finding("w1c_rmw", "diff_candidate", f["name"], expected="held", observed="cleared",
                                    reason="RMW writes back a set W1C bit that was not the intended target"))
    return hazards
