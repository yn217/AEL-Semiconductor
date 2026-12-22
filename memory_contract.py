"""Memory/SRAM analysis rules (docs/42 §9.2). CANDIDATE contract: docs/42 §9 is an unadopted extension proposal, so
this is a library with no schema/OpenAPI type. The Core decides; the UI must not re-implement these rules.

Nothing is inferred: missing evidence yields "unknown", an unspecified write priority is a diagnostic (never a
guessed winner), and accesses in different clock domains never share an edge.
"""

READ_RESULTS = ("old", "new", "no_change", "undefined", "unknown")
MAPPINGS = ("low_interleave", "high_partition")
UNKNOWN = "unknown"


def _is_int(v):
    return type(v) is int


def _pos(v):
    return _is_int(v) and v > 0


def check_memory(memory):
    """Structural findings for depth/width/bankCount/mapping."""
    out = []
    for key in ("depth", "width"):
        if not _pos(memory.get(key)):
            out.append(dict(code="BAD_" + key.upper()))
    banks = memory.get("bankCount", 1)
    if not _pos(banks):
        out.append(dict(code="BAD_BANK_COUNT"))
    elif _pos(memory.get("depth")) and memory["depth"] % banks:
        out.append(dict(code="DEPTH_NOT_DIVISIBLE_BY_BANKS"))
    if banks != 1 and memory.get("addressMapping") not in MAPPINGS:
        out.append(dict(code="UNKNOWN_ADDRESS_MAPPING"))
    return out


def check_address(memory, address):
    """status in_range / out_of_range; unknown when depth or address is not a usable integer."""
    if not _pos(memory.get("depth")) or not _is_int(address):
        return dict(status=UNKNOWN)
    return dict(status="in_range" if 0 <= address < memory["depth"] else "out_of_range")


def check_mask(memory, port, mask):
    """Mask must fit width/granularity lanes. Granularity absent -> unknown (no whole-word assumption)."""
    width, gran = memory.get("width"), port.get("writeMaskGranularity")
    if not _pos(width) or not _pos(gran) or not _is_int(mask):
        return dict(status=UNKNOWN)
    if width % gran:
        return dict(status="bad_granularity", code="WIDTH_NOT_MULTIPLE_OF_GRANULARITY")
    lanes = width // gran
    if mask < 0 or mask >= 1 << lanes:
        return dict(status="out_of_range", lanes=lanes)
    return dict(status="ok", lanes=lanes)


def bank_row(memory, address):
    """Explicit bank/row translation; unknown for an unspecified mapping or out-of-range address."""
    banks = memory.get("bankCount", 1)
    if check_memory(memory) or check_address(memory, address)["status"] != "in_range":
        return dict(status=UNKNOWN)
    if banks == 1:
        return dict(status="ok", bank=0, row=address)
    if memory["addressMapping"] == "low_interleave":
        return dict(status="ok", bank=address % banks, row=address // banks)
    rows = memory["depth"] // banks
    return dict(status="ok", bank=address // rows, row=address % rows)


def classify_pair(memory, a, b):
    """Address relation (same_address / same_bank_diff_address / diff_bank) and, for the same address, mask relation."""
    ta, tb = bank_row(memory, a.get("address")), bank_row(memory, b.get("address"))
    if ta["status"] != "ok" or tb["status"] != "ok":
        return dict(addressRelation=UNKNOWN, maskRelation=UNKNOWN)
    if a["address"] == b["address"]:
        rel = "same_address"
    elif ta["bank"] == tb["bank"]:
        rel = "same_bank_diff_address"
    else:
        rel = "diff_bank"
    ma, mb = a.get("mask"), b.get("mask")
    if rel != "same_address":
        mask = "not_applicable"
    elif not _is_int(ma) or not _is_int(mb) or ma < 0 or mb < 0:
        mask = UNKNOWN
    else:
        mask = "overlap" if ma & mb else "disjoint"
    return dict(addressRelation=rel, maskRelation=mask)


def read_timing(accept_cycle, latency, consume_cycle=None):
    """Accept (request taken), present (data valid at latency) and consume (receiver takes it) are separate points."""
    if not _is_int(accept_cycle) or not _is_int(latency) or latency < 0:
        return dict(acceptCycle=None, presentCycle=None, consumeCycle=None, status=UNKNOWN)
    present = accept_cycle + latency
    if consume_cycle is None:
        return dict(acceptCycle=accept_cycle, presentCycle=present, consumeCycle=None, status=UNKNOWN)
    if not _is_int(consume_cycle) or consume_cycle < present:
        return dict(acceptCycle=accept_cycle, presentCycle=present, consumeCycle=None, status="consume_before_present")
    return dict(acceptCycle=accept_cycle, presentCycle=present, consumeCycle=consume_cycle, status="ok")


def read_response(read_result, old, new, previous_output):
    """Value the read port shows. no_change keeps the previous output; undefined/unknown yield no value."""
    if read_result not in READ_RESULTS:
        raise ValueError("readResult must be one of %s" % (READ_RESULTS,))
    value = {"old": old, "new": new, "no_change": previous_output}.get(read_result)
    if value is None:
        return dict(status=read_result if read_result in ("undefined", UNKNOWN) else UNKNOWN, value=None)
    return dict(status=read_result, value=value)


def memory_update(write_result, old, new):
    """Memory content after the cycle, decided from the write side only (independent of the read response)."""
    if write_result == "written":
        return dict(status="written", value=new)
    if write_result == "not_written":
        return dict(status="not_written", value=old)
    if write_result == "undefined":
        return dict(status="undefined", value=None)
    return dict(status=UNKNOWN, value=None)


def collide(rule, old, new, previous_output):
    """Read response and memory update are separate judgments for one same-address read/write collision."""
    return dict(read=read_response(rule.get("readResult"), old, new, previous_output),
                update=memory_update(rule.get("writeResult"), old, new))


def diagnose_write_write(memory, a, b, priority=None):
    """Duplicate write needs an explicit priority when addresses match and masks overlap; never pick a winner."""
    rel = classify_pair(memory, a, b)
    if rel["addressRelation"] == UNKNOWN or (rel["addressRelation"] == "same_address" and rel["maskRelation"] == UNKNOWN):
        return dict(status=UNKNOWN, **rel)
    if rel["addressRelation"] != "same_address" or rel["maskRelation"] == "disjoint":
        return dict(status="no_conflict", **rel)
    if priority in (None, ""):
        return dict(status="diagnostic", code="MISSING_WRITE_PRIORITY", **rel)
    return dict(status="resolved", priority=priority, **rel)


def check_common_edge(port_a, port_b, common_edge=False):
    """Different clock domains must not be given a common edge; their collision timing is undefined."""
    da, db = port_a.get("domainRef"), port_b.get("domainRef")
    if not da or not db:
        return dict(status=UNKNOWN)
    if da == db:
        return dict(status="same_domain")
    if common_edge:
        return dict(status="violation", code="CROSS_DOMAIN_COMMON_EDGE")
    return dict(status="timing_undefined", code="CROSS_DOMAIN_COLLISION_UNDEFINED")
