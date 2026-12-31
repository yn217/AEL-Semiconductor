"""Register-map / CSR combination exploration (docs/37 §8.3). CANDIDATE contract: no schema/OpenAPI type is added.

Each axis yields candidate cases registered as drafts for the 33-35 combination review. A case keeps three separate
expectations (response, field update, non-target bits). A value is filled only when csr_model can derive it from the
supplied inputs AND the case carries a source anchor, or when the caller supplies it with a source anchor; otherwise
it stays "unknown". A structurally broken register (overlap, range, name, alias) derives nothing. Bits owned by no
field are reported as unownedMask and never derived. Axis status keeps "explored", "not_applicable" (needs a reason)
and "unexplored" (default) apart. Nothing is judged PASS here.
"""
import csr_model

AXES = ("hit_miss", "alignment", "permission", "byte_enable", "old_value", "sw_clear_hw_set",
        "lock_write", "shadow_commit_reset", "read_hw_update")
EXPECTATIONS = ("response", "fieldUpdate", "nonTargetBits")
REQUIRED_INPUTS = {
    "hit_miss": ("address",),
    "alignment": ("address", "size"),
    "permission": ("address", "access"),
    "byte_enable": ("old", "data", "byteEnable"),
    "old_value": ("old", "data"),
    "sw_clear_hw_set": ("old", "swClear", "hwSet"),
    "lock_write": ("locked", "data"),
    "shadow_commit_reset": ("shadowPending", "commit", "reset"),
    "read_hw_update": ("old", "hwSet"),
}
UNKNOWN = dict(value="unknown")
_STATUSES = ("explored", "not_applicable")
STRUCTURAL_CODES = frozenset(("BAD_WIDTH", "MISSING_NAME", "BAD_RANGE", "OUT_OF_RANGE", "OVERLAP", "DUPLICATE_NAME",
                              "ALIAS_RANGE_MISMATCH", "ALIAS_TARGET_MISSING", "UNKNOWN_ACCESS", "RESET_OUT_OF_RANGE"))


def _expectation(value=None, anchors=()):
    if value is None:
        return dict(UNKNOWN, basis=[])
    return dict(value=value, basis=list(anchors))


def _field_bits(field):
    return ((1 << (field["msb"] - field["lsb"] + 1)) - 1) << field["lsb"]


def _unowned_mask(register):
    owned = 0
    for f in register["fields"]:
        owned |= _field_bits(f)
    return ((1 << register["width"]) - 1) & ~owned


_INT_INPUTS = ("address", "size", "old", "data", "swClear", "hwSet", "byteEnable")
_BOOL_INPUTS = ("locked", "shadowPending", "commit", "reset")


def _check_inputs(register, case):
    width = register["width"]
    for key in _INT_INPUTS:
        if key not in case:
            continue
        value = case[key]
        if type(value) is not int or value < 0:
            raise ValueError(f"{key} must be a non-negative integer")
    for key in ("old", "data", "swClear", "hwSet"):
        if key in case and case[key] >= 1 << width:
            raise ValueError(f"{key} exceeds register width")
    if "byteEnable" in case and width % 8 == 0 and case["byteEnable"] >= 1 << (width // 8):
        raise ValueError("byteEnable exceeds lane count")
    for key in _BOOL_INPUTS:
        if key in case and type(case[key]) is not bool:
            raise ValueError(f"{key} must be a boolean")
    if "access" in case and not isinstance(case["access"], str):
        raise ValueError("access must be a string")
    if "priority" in case and case["priority"] is not None and not isinstance(case["priority"], str):
        raise ValueError("priority must be a string")


def _race_target(fields, case):
    """The single W1C bit touched by SW clear or HW set, with its field; None when no such bit exists."""
    touched = case["swClear"] | case["hwSet"]
    if touched == 0 or touched & (touched - 1):
        return None
    bit = touched.bit_length() - 1
    owners = [f for f in fields if f["lsb"] <= bit <= f["msb"]]
    if len(owners) != 1 or owners[0]["lsb"] != bit or owners[0]["msb"] != bit or owners[0].get("access") != "W1C":
        return None
    return owners[0], bit


def _derived(axis, register, case, structural):
    """Values csr_model computes from the inputs; only returned when the case carries a source anchor.

    docs/37 gives no lock rule and no default byte-enable lanes, so those inputs leave the value unknown.
    """
    if structural or case.get("locked") is True:
        return {}
    if axis in ("byte_enable", "old_value") and "byteEnable" not in case:
        return {}
    if axis in ("byte_enable", "old_value"):
        width, fields = register["width"], register["fields"]
        rows = csr_model.sw_write(width, fields, case["old"], case["data"], case.get("byteEnable"))
        update = {r["name"]: r["next"] for r in rows}
        if not case.get("anchorRefs") or any(v is None for v in update.values()):
            return {}
        lanes = csr_model._lane_mask(width, case.get("byteEnable"))
        covered = 0
        owned = 0
        for f in fields:
            bits = _field_bits(f)
            owned |= bits
            if f.get("access") in ("RW", "WO", "W1C", "W1S"):
                covered |= bits & lanes
        non_target = owned & ~covered
        return dict(fieldUpdate=update, nonTargetBits=dict(mask=non_target, value=case["old"] & non_target))
    if axis == "sw_clear_hw_set":
        target = _race_target(register["fields"], case)
        if target is None or not case.get("anchorRefs"):
            return {}
        field, bit = target
        race = csr_model.sw_hw_race(case["old"] >> bit & 1, case["swClear"] >> bit & 1, case["hwSet"] >> bit & 1,
                                    case.get("priority"))
        if race["status"] != "resolved":
            return {}
        if race.get("priority") is not None and not case.get("priorityAnchorRefs"):
            return {}
        return dict(fieldUpdate={field["name"]: race["next"]})
    return {}


def _hit(register, address):
    if "offsetBytes" not in register:
        return None
    base = register["offsetBytes"]
    if type(base) is not int or base < 0:
        raise ValueError("offsetBytes must be a non-negative integer")
    count, stride = register.get("count", 1), register.get("strideBytes")
    if type(count) is not int or count < 1:
        raise ValueError("count must be a positive integer")
    if count > 1 and (type(stride) is not int or stride < (register["width"] + 7) // 8):
        return None  # The array layout is unknown or overlaps.
    if address < base:
        return False
    index = (address - base) // stride if count > 1 else 0
    start = base + (index * stride if count > 1 else 0)
    return index < count and address < start + (register["width"] + 7) // 8


def _bus_access(axis, register, case, structural):
    """Evaluate an explicitly supplied, single-register write context.

    The context must describe this exact register. Address and size in the
    exploration case must agree with the bus request; no read policy is inferred.
    """
    from sael.core.csr_bus_write import analyze_write

    context = case['busAccess']
    if axis not in ('hit_miss', 'alignment', 'permission') or not isinstance(context, dict):
        raise ValueError('busAccess requires a hit_miss, alignment or permission write case')
    block, request, policy = (context.get(k) for k in ('block', 'request', 'policy'))
    if not all(isinstance(x, dict) for x in (block, request, policy)):
        raise ValueError('busAccess needs block, request and policy')
    regs = block.get('registers')
    if (not isinstance(regs, list) or len(regs) != 1 or not isinstance(regs[0], dict)
            or not isinstance(register.get('name'), str) or not register['name']
            or 'offsetBytes' not in register or regs[0].get('name') != register['name']
            or regs[0].get('offsetBytes') != register['offsetBytes']
            or regs[0].get('widthBits') != register['width'] or regs[0].get('fields') != register['fields']):
        raise ValueError('busAccess block must describe the explored register exactly')
    if (request.get('address') != case.get('address')
            or ('size' in case and request.get('sizeBytes') != case['size'])
            or ('access' in case and case['access'] != 'write')):
        raise ValueError('busAccess request conflicts with case inputs')
    result = analyze_write(block, request, policy)
    if structural:
        return {}, result
    derived = {}
    if result.get('response') is not None:
        derived['response'] = result['response']
    effects = result.get('effects')
    old = request.get('old')
    width = register['width']
    if (not isinstance(effects, dict) or type(old) is not int or not 0 <= old < 1 << width):
        return derived, result
    fields = [f for f in register['fields'] if f.get('aliasOf') is None]
    owned = sum(_field_bits(f) for f in fields)  # structural checks exclude overlapping canonical fields
    if effects['status'] == 'held':
        derived['fieldUpdate'] = {f['name']: (old & _field_bits(f)) >> f['lsb'] for f in fields}
        derived['nonTargetBits'] = dict(mask=owned, value=old & owned)
    elif effects['status'] == 'analyzed':
        rows = effects['fields']
        if all(r['next'] is not None for r in rows):
            derived['fieldUpdate'] = {r['name']: r['next'] for r in rows}
        size, address, enables = request['sizeBytes'], request['address'], request['byteEnable']
        start = block['baseBytes'] + register['offsetBytes']
        lanes = 0
        for i in range(size):
            if enables >> i & 1:
                lane = address - start + i
                if block['endianness'] == 'big':
                    lane = width // 8 - 1 - lane
                lanes |= 255 << (8 * lane)
        writable = 0
        for f in fields:
            if f.get('access') in ('RW', 'WO', 'W1C', 'W1S'):
                writable |= _field_bits(f)
        untouched = owned & ~(writable & lanes)
        derived['nonTargetBits'] = dict(mask=untouched, value=old & untouched)
    return derived, result


def build_case(axis, register, case, index, structural):
    if axis not in AXES:
        raise ValueError("unknown axis")
    missing = [k for k in REQUIRED_INPUTS[axis] if k not in case]
    if missing:
        raise ValueError(f"{axis} case needs inputs: {', '.join(missing)}")
    _check_inputs(register, case)
    bus_result = None
    if 'busAccess' in case:
        derived, bus_result = _bus_access(axis, register, case, structural)
        if not case.get('anchorRefs'):
            derived = {}
    else:
        derived = _derived(axis, register, case, structural)
    given = case.get("expected", {})
    if set(given) - set(EXPECTATIONS):
        raise ValueError("unknown expectation key")
    anchors = list(case.get("anchorRefs", [])) + list(case.get("priorityAnchorRefs", []))
    if bus_result is not None:
        anchors += list(bus_result.get('sourceAnchors', []))
    expectations = {}
    for key in EXPECTATIONS:
        if key in given:
            item = given[key]
            if not item.get("anchorRefs"):
                expectations[key] = dict(_expectation(), note="supplied value ignored: no source anchor")
                continue
            if "value" not in item:
                raise ValueError(f"{key} needs a value")
            expectations[key] = _expectation(item["value"], item["anchorRefs"])
        elif key in derived:
            expectations[key] = _expectation(derived[key], anchors)
        else:
            expectations[key] = _expectation()
    inputs = {k: v for k, v in case.items() if k not in ("expected", "anchorRefs", "priorityAnchorRefs")}
    if axis == "hit_miss":
        if bus_result is not None:
            start = case['busAccess']['block']['baseBytes'] + register['offsetBytes']
            hit = start <= case['address'] < start + (register['width'] + 7) // 8
        else:
            hit = _hit(register, case["address"])
        if hit is not None:
            inputs["hit"] = hit
    result = dict(id=f"CSR-{axis}-{index}", axis=axis, status="draft", behaviorVerified=False,
                  inputs=inputs, unownedMask=_unowned_mask(register), expectations=expectations)
    if bus_result is not None:
        result['busAccessResult'] = bus_result
    return result


def _missing_sides(axis, built):
    if axis != "hit_miss":
        return []
    seen = {c["inputs"].get("hit") for c in built}
    return [side for side, value in (("hit", True), ("miss", False)) if value not in seen]


DERIVED_AXES = ("byte_enable", "old_value", "sw_clear_hw_set")
NO_RULE_AXES = tuple(a for a in AXES if a not in DERIVED_AXES)   # docs/37 8.3 gives no derivation rule: stay unknown


def explore(register, declarations, obligations=None, profile_id=None, spec_version=None, verification=None, snapshot=None):
    """Per-axis status, draft cases (33-35 registration) and obligation links (09). Absent axes stay unexplored.

    profile_id/spec_version are carried so interaction_cases.register_csr_candidates can reject other profiles/versions.
    """
    findings = csr_model.check_register(register["width"], register["fields"])
    structural = any(f["code"] in STRUCTURAL_CODES for f in findings)
    obligations = obligations or {}
    for axis in set(declarations) | set(obligations):
        if axis not in AXES:
            raise ValueError(f"unknown axis: {axis}")
    axes, cases = {}, []
    for axis in AXES:
        decl = declarations.get(axis)
        links = list(obligations.get(axis, []))
        if decl is None:
            axes[axis] = dict(status="unexplored", obligationRefs=links)
            continue
        status = decl.get("status")
        if status not in _STATUSES:
            raise ValueError("status must be explored or not_applicable")
        if status == "not_applicable":
            if not decl.get("reason") or not decl.get("anchorRefs"):
                raise ValueError("not_applicable needs a reason and source anchor")
            axes[axis] = dict(status=status, reason=decl["reason"], anchorRefs=list(decl["anchorRefs"]),
                              obligationRefs=links)
            continue
        built = [build_case(axis, register, c, i, structural) for i, c in enumerate(decl.get("cases", []), 1)]
        if not built:
            raise ValueError("explored axis needs at least one case")
        cases.extend(built)
        axes[axis] = dict(status=status, caseIds=[c["id"] for c in built], obligationRefs=links,
                          missingSides=_missing_sides(axis, built))
    for axis in AXES:
        axes[axis]["derivation"] = "csr_model" if axis in DERIVED_AXES else "none"
    from sael.core.hardware_verification_trace import trace_payload
    return dict(profileId=profile_id, specVersion=spec_version, registerFindings=findings, axes=axes, cases=cases,
                verificationTrace=trace_payload(verification, snapshot, profile_id),
                unexplored=[a for a in AXES if axes[a]["status"] == "unexplored"],
                unmappedObligations=[a for a in AXES
                                     if axes[a]["status"] == "explored" and not axes[a]["obligationRefs"]])


def candidate_page(register, axis, values, *, profile_id, spec_version, snapshot_id, cursor=None,
                   size=100, anchor_refs=()):
    """Enumerate an explicitly supplied finite CSR input space without approving its cases.

    The cursor is bound to the register, input axes and review context. Expectations
    use the same anchored derivation rules as manually supplied cases.
    """
    from exploration_plan import mixed_radix, product_count
    from integer_partitions import digest

    if axis not in AXES or not isinstance(values, dict) or not values:
        raise ValueError("Invalid CSR input space")
    allowed = set(_INT_INPUTS + _BOOL_INPUTS + ("access", "priority"))
    if not set(REQUIRED_INPUTS[axis]) <= set(values) or set(values) - allowed:
        raise ValueError("CSR input space has missing or unsupported inputs")
    if any(not isinstance(v, list) or not 1 <= len(v) <= 1000 for v in values.values()):
        raise ValueError("Each CSR input needs a nonempty finite list")
    for name, entries in values.items():
        for value in entries:
            _check_inputs(register, {name: value})
        if len(set(entries)) != len(entries):
            raise ValueError("Duplicate CSR input value: " + name)
    if not all(isinstance(v, str) and v for v in (profile_id, spec_version, snapshot_id)):
        raise ValueError("Profile, version and snapshot are required")
    if not isinstance(anchor_refs, (list, tuple)) or not all(isinstance(a, str) and a for a in anchor_refs):
        raise ValueError("Invalid source anchors")
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError("Invalid CSR page size")
    names = sorted(values)
    sizes = [len(values[n]) for n in names]
    total = product_count(sizes)
    scope = digest([register, axis, values, profile_id, spec_version, snapshot_id, list(anchor_refs)])
    if cursor is None:
        start = 0
    else:
        if (not isinstance(cursor, dict) or cursor.get("scopeDigest") != scope
                or not isinstance(cursor.get("nextOrdinal"), str)
                or not cursor["nextOrdinal"].isascii() or not cursor["nextOrdinal"].isdecimal()
                or len(cursor["nextOrdinal"]) > 256
                or (len(cursor["nextOrdinal"]) > 1 and cursor["nextOrdinal"][0] == "0")):
            raise ValueError("CSR cursor does not match the current scope")
        start = int(cursor["nextOrdinal"])
    if start > total:
        raise ValueError("CSR cursor outside the input space")
    findings = csr_model.check_register(register["width"], register["fields"])
    structural = any(f["code"] in STRUCTURAL_CODES for f in findings)
    rows = []
    end = min(total, start + size)
    for ordinal in range(start, end):
        indexes = mixed_radix(ordinal, sizes)
        case = {name: values[name][i] for name, i in zip(names, indexes)}
        case["anchorRefs"] = list(anchor_refs)
        rows.append(dict(ordinal=str(ordinal), **build_case(axis, register, case, ordinal + 1, structural)))
    return dict(scopeDigest=scope, total=str(total), rows=rows,
                cursor=dict(scopeDigest=scope, nextOrdinal=str(end)) if end < total else None,
                status="partial" if end < total else "enumerated", behaviorVerified=False)
