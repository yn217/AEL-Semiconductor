"""Register-map / CSR combination exploration (docs/37 §8.3). CANDIDATE contract: no schema/OpenAPI type is added.

Each axis yields candidate cases registered as drafts for the 33-35 combination review. A case keeps three separate
expectations (response, field update, non-target bits). A value is filled only when csr_model can derive it from the
supplied inputs AND the case carries a source anchor, or when the caller supplies it with a source anchor; otherwise
it stays "unknown". Bits owned by no field are reported as unownedMask and never derived. Axis status keeps
"explored", "not_applicable" (needs a reason) and "unexplored" (default) apart. Nothing is judged PASS here.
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
    "shadow_commit_reset": ("shadowPending", "reset"),
    "read_hw_update": ("old", "hwSet"),
}
UNKNOWN = dict(value="unknown")
_STATUSES = ("explored", "not_applicable")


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
_BOOL_INPUTS = ("locked", "shadowPending")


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


def _derived(axis, register, case):
    """Values csr_model computes from the inputs; only returned when the case carries a source anchor.

    docs/37 gives no lock rule and no default byte-enable lanes, so those inputs leave the value unknown.
    """
    if case.get("locked") is True:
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
        race = csr_model.sw_hw_race(case["old"], case["swClear"], case["hwSet"], case.get("priority"))
        if not case.get("anchorRefs") or race["status"] != "resolved":
            return {}
        if race.get("priority") is not None and not case.get("priorityAnchorRefs"):
            return {}
        return dict(fieldUpdate=race["next"])
    return {}


def build_case(axis, register, case, index):
    if axis not in AXES:
        raise ValueError("unknown axis")
    missing = [k for k in REQUIRED_INPUTS[axis] if k not in case]
    if missing:
        raise ValueError(f"{axis} case needs inputs: {', '.join(missing)}")
    _check_inputs(register, case)
    derived = _derived(axis, register, case)
    given = case.get("expected", {})
    if set(given) - set(EXPECTATIONS):
        raise ValueError("unknown expectation key")
    anchors = list(case.get("anchorRefs", [])) + list(case.get("priorityAnchorRefs", []))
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
    return dict(id=f"CSR-{axis}-{index}", axis=axis, status="draft", behaviorVerified=False,
                inputs={k: v for k, v in case.items() if k not in ("expected", "anchorRefs", "priorityAnchorRefs")},
                unownedMask=_unowned_mask(register), expectations=expectations)


DERIVED_AXES = ("byte_enable", "old_value", "sw_clear_hw_set")
NO_RULE_AXES = tuple(a for a in AXES if a not in DERIVED_AXES)   # docs/37 8.3 gives no derivation rule: stay unknown


def explore(register, declarations, obligations=None, profile_id=None, spec_version=None):
    """Per-axis status, draft cases (33-35 registration) and obligation links (09). Absent axes stay unexplored.

    profile_id/spec_version are carried so interaction_cases.register_csr_candidates can reject other profiles/versions.
    """
    findings = csr_model.check_register(register["width"], register["fields"])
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
        built = [build_case(axis, register, c, i) for i, c in enumerate(decl.get("cases", []), 1)]
        if not built:
            raise ValueError("explored axis needs at least one case")
        cases.extend(built)
        axes[axis] = dict(status=status, caseIds=[c["id"] for c in built], obligationRefs=links)
    for axis in AXES:
        axes[axis]["derivation"] = "csr_model" if axis in DERIVED_AXES else "none"
    return dict(profileId=profile_id, specVersion=spec_version, registerFindings=findings, axes=axes, cases=cases,
                unexplored=[a for a in AXES if axes[a]["status"] == "unexplored"],
                unmappedObligations=[a for a in AXES
                                     if axes[a]["status"] == "explored" and not axes[a]["obligationRefs"]])
