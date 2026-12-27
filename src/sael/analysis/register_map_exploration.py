"""Register-map / CSR combination exploration (docs/37 §8.3). CANDIDATE contract: no schema/OpenAPI type is added.

Each axis yields candidate cases registered as drafts for the 33-35 combination review. A case keeps three separate
expectations (response, field update, non-target bits). A value is filled only when csr_model can derive it from the
supplied inputs or when the caller supplies it with a source anchor; otherwise it stays "unknown". Axis status keeps
"explored", "not_applicable" (needs a reason) and "unexplored" (default) apart. Nothing is judged PASS here.
"""
import csr_model

AXES = ("hit_miss", "alignment", "permission", "byte_enable", "old_value", "sw_clear_hw_set",
        "lock_write", "shadow_commit_reset", "read_hw_update")
EXPECTATIONS = ("response", "fieldUpdate", "nonTargetBits")
UNKNOWN = dict(value="unknown")
_STATUSES = ("explored", "not_applicable")


def _expectation(value=None, anchors=()):
    if value is None:
        return dict(UNKNOWN, basis=[])
    return dict(value=value, basis=list(anchors))


def _derived(axis, register, case):
    """Values csr_model can compute from the inputs. Returns {} when the axis has no implemented rule."""
    width, fields = register["width"], register["fields"]
    if axis in ("byte_enable", "old_value"):
        rows = csr_model.sw_write(width, fields, case["old"], case["data"], case.get("byteEnable"))
        update = {r["name"]: r["next"] for r in rows}
        if any(v is None for v in update.values()):
            return {}
        covered = 0
        lanes = csr_model._lane_mask(width, case.get("byteEnable"))
        for f in fields:
            if f.get("access") in ("RW", "WO", "W1C", "W1S"):
                covered |= (((1 << (f["msb"] - f["lsb"] + 1)) - 1) << f["lsb"]) & lanes
        full = (1 << width) - 1
        return dict(fieldUpdate=update, nonTargetBits=dict(mask=full & ~covered, value=case["old"] & ~covered & full))
    if axis == "sw_clear_hw_set":
        race = csr_model.sw_hw_race(case["old"], case["swClear"], case["hwSet"], case.get("priority"))
        return dict(fieldUpdate=race["next"]) if race["status"] == "resolved" else {}
    return {}


def build_case(axis, register, case, index):
    if axis not in AXES:
        raise ValueError("unknown axis")
    derived = _derived(axis, register, case)
    given = case.get("expected", {})
    if set(given) - set(EXPECTATIONS):
        raise ValueError("unknown expectation key")
    expectations = {}
    for key in EXPECTATIONS:
        if key in given:
            item = given[key]
            if not item.get("anchorRefs"):
                expectations[key] = _expectation()
                expectations[key]["note"] = "supplied value ignored: no source anchor"
                continue
            expectations[key] = _expectation(item["value"], item["anchorRefs"])
        elif key in derived:
            expectations[key] = _expectation(derived[key], case.get("anchorRefs", ()))
        else:
            expectations[key] = _expectation()
    return dict(id=f"CSR-{axis}-{index}", axis=axis, status="draft", behaviorVerified=False,
                inputs={k: v for k, v in case.items() if k not in ("expected", "anchorRefs")},
                expectations=expectations)


DERIVED_AXES = ("byte_enable", "old_value", "sw_clear_hw_set")
NO_RULE_AXES = tuple(a for a in AXES if a not in DERIVED_AXES)   # docs/37 8.3 gives no derivation rule: stay unknown


def explore(register, declarations, obligations=None, profile_id=None, spec_version=None, verification=None, snapshot=None):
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
    from sael.core.hardware_verification_trace import trace_payload
    return dict(profileId=profile_id, specVersion=spec_version, registerFindings=findings, axes=axes, cases=cases,
                verificationTrace=trace_payload(verification, snapshot, profile_id),
                unexplored=[a for a in AXES if axes[a]["status"] == "unexplored"],
                unmappedObligations=[a for a in AXES
                                     if axes[a]["status"] == "explored" and not axes[a]["obligationRefs"]])
