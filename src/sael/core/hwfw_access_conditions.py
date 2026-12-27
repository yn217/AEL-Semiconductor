"""Static HW policy versus declared FW access checks for EXT-119.

Accepts resolved byte addresses and explicit policy values. It does not parse
FW, infer permissions or claim bus acceptance.
"""
from .hwfw_consistency import _by_name, _finding, _with_refs, _int, _compare_value


def compare_access_conditions(hw_registers, accesses):
    """Check explicitly declared accesses against their named HW register.

    Register accessConditions may declare kinds, widthsBits, alignmentBytes,
    allowedByteEnables and requiredConditions (a name-to-bool map). FW accesses
    supply registerName, kind, address, widthBits, byteEnable and conditions.
    Missing policy or observed values remain unknown.
    """
    registers = _by_name(hw_registers, "HW registers")
    if not isinstance(accesses, list):
        raise ValueError("FW accesses must be a list")
    findings, ids = [], set()
    for access in accesses:
        if not isinstance(access, dict) or not isinstance(access.get("id"), str) or not access["id"]:
            raise ValueError("FW access requires an id")
        ref = access["id"]
        if ref in ids:
            raise ValueError("duplicate FW access id " + ref)
        ids.add(ref)
        name = access.get("registerName")
        reg = registers.get(name) if isinstance(name, str) else None
        if reg is None:
            findings.append(_with_refs(_finding("access_register", "unknown", ref,
                reason="named HW register unresolved"), None, access))
            continue
        policy = reg.get("accessConditions")
        if policy is None:
            policy = {}
        if not isinstance(policy, dict):
            raise ValueError("accessConditions must be an object")

        def add(finding):
            findings.append(_with_refs(finding, reg, access))

        add(_compare_value("access_address", ref, reg.get("address"), access.get("address"), _int))

        def membership(kind, allowed, value, valid):
            if not isinstance(allowed, list) or not all(valid(v) for v in allowed) or not valid(value):
                return _finding(kind, "unknown", ref, allowed, value, "policy or access value unresolved")
            return _finding(kind, "match_scoped" if value in allowed else "diff_candidate",
                            ref, allowed, value, None if value in allowed else "value outside declared policy")

        add(membership("access_kind", policy.get("kinds"), access.get("kind"),
                       lambda v: isinstance(v, str) and v in ("read", "write", "rmw", "poll")))
        add(membership("access_width", policy.get("widthsBits"), access.get("widthBits"),
                       lambda v: _int(v) and v > 0))
        alignment, address = policy.get("alignmentBytes"), access.get("address")
        if not _int(alignment) or alignment < 1 or not _int(address):
            add(_finding("access_alignment", "unknown", ref, alignment, address, "alignment or address unresolved"))
        else:
            add(_finding("access_alignment", "match_scoped" if address % alignment == 0 else "diff_candidate",
                         ref, alignment, address, None if address % alignment == 0 else "address is unaligned"))
        if access.get("kind") in ("write", "rmw"):
            enable, width = access.get("byteEnable"), access.get("widthBits")
            if _int(enable) and _int(width) and width > 0 and enable.bit_length() > (width + 7) // 8:
                add(_finding("access_byte_enable", "diff_candidate", ref, policy.get("allowedByteEnables"),
                             enable, "byte enable exceeds access width"))
            else:
                add(membership("access_byte_enable", policy.get("allowedByteEnables"), enable, _int))
        required, actual = policy.get("requiredConditions"), access.get("conditions")
        if (not isinstance(required, dict) or not isinstance(actual, dict) or
                any(not isinstance(k, str) or not k for k in required)):
            add(_finding("access_conditions", "unknown", ref, required, actual, "conditions unresolved"))
        elif not required:
            add(_finding("access_conditions", "match_scoped", ref, {}, {}))
        else:
            for name, value in sorted(required.items()):
                add(_compare_value("access_condition", ref + "." + name, value, actual.get(name),
                                   lambda v: type(v) is bool))
    return findings
