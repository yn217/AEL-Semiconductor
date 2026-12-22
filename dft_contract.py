"""DFT / Scan / MBIST analysis rules (docs/49 §9.2). CANDIDATE contract: docs/49 §9 is an unadopted extension
proposal, so this is a library only and adds no schema/OpenAPI type.

Verdicts are "ok", "violation" or "unknown". Missing evidence (None / absent key) is always "unknown": it is never
read as 0, as "not applicable", or as a pass. Judgement lives here in Core; the UI only displays these results.
"""

OK, VIOLATION, UNKNOWN = "ok", "violation", "unknown"
MEMORY_EVENTS = ("start", "done", "fail", "repair", "recovery_init")


def _verdict(findings, unknowns):
    if findings:
        return VIOLATION
    return UNKNOWN if unknowns else OK


def _flag(value, name):
    if value is not None and type(value) is not bool:
        raise ValueError(f"{name} must be True, False or None")
    return value


def check_mode_exclusion(modes):
    """modes: [{id, kind: 'functional'|'test', active: bool|None}]. Functional and test must not be active together."""
    findings, unknowns, active = [], [], {"functional": [], "test": []}
    for mode in modes:
        if mode.get("kind") not in active:
            unknowns.append(dict(code="MODE_KIND_UNKNOWN", id=mode.get("id")))
            continue
        state = _flag(mode.get("active"), "active")
        if state is None:
            unknowns.append(dict(code="MODE_STATE_UNKNOWN", id=mode.get("id")))
        elif state:
            active[mode["kind"]].append(mode.get("id"))
    if active["functional"] and active["test"]:
        findings.append(dict(code="MODE_NOT_EXCLUSIVE", functional=active["functional"], test=active["test"]))
    return dict(status=_verdict(findings, unknowns), findings=findings, unknowns=unknowns)


def check_clock_reset_switch(test_mode, functional_mode):
    """A test mode must declare clock and reset handling; refs differing from the functional mode are reported as a
    switch that needs its own expectation, not silently accepted."""
    findings, unknowns, switches = [], [], []
    for key, code in (("clockRefs", "CLOCK"), ("resetRules", "RESET")):
        test, func = test_mode.get(key), functional_mode.get(key)
        if test is None or func is None:
            unknowns.append(dict(code=f"{code}_UNDEFINED", key=key))   # undefined is not "same" and not empty
        elif set(test) != set(func):
            switches.append(dict(code=f"{code}_SWITCH", key=key, functional=list(func), test=list(test)))
    if any(s["key"] == "clockRefs" for s in switches) and test_mode.get("resetRules") == []:
        findings.append(dict(code="CLOCK_SWITCH_WITHOUT_RESET_RULE"))
    return dict(status=_verdict(findings, unknowns), findings=findings, unknowns=unknowns, switches=switches)


def scan_phase(scan_enable, capture_pulse=None):
    """shift: SE=1. capture: SE=0 with a capture clock pulse. SE=0 without a pulse is idle; unknown inputs stay unknown."""
    se, pulse = _flag(scan_enable, "scan_enable"), _flag(capture_pulse, "capture_pulse")
    if se is None:
        return UNKNOWN
    if se:
        return "shift"
    if pulse is None:
        return UNKNOWN
    return "capture" if pulse else "idle"


def check_scan_phases(phase_expectations):
    """{'shift': expectation|None, 'capture': expectation|None}: both must be defined and distinct."""
    findings, unknowns = [], []
    shift, capture = phase_expectations.get("shift"), phase_expectations.get("capture")
    for name, value in (("shift", shift), ("capture", capture)):
        if value is None:
            unknowns.append(dict(code="PHASE_EXPECTATION_MISSING", phase=name))
    if shift is not None and shift == capture:
        findings.append(dict(code="PHASES_NOT_DISTINGUISHED"))
    return dict(status=_verdict(findings, unknowns), findings=findings, unknowns=unknowns)


def check_memory_assignment(target_memories, assignments):
    """target_memories: [memoryRef]|None. assignments: [{memoryRef, algorithmRef}]|None (MemoryTest records)."""
    if target_memories is None or assignments is None:
        return dict(status=UNKNOWN, findings=[], unknowns=[dict(code="MEMORY_LIST_UNDEFINED")])
    findings, assigned = [], {}
    for item in assignments:
        ref = item.get("memoryRef")
        if ref in assigned:
            findings.append(dict(code="DUPLICATE_ASSIGNMENT", memoryRef=ref))
        assigned[ref] = item
    for ref in target_memories:
        if ref not in assigned:
            findings.append(dict(code="UNASSIGNED_MEMORY", memoryRef=ref))
        elif not assigned[ref].get("algorithmRef"):
            findings.append(dict(code="NO_ALGORITHM", memoryRef=ref))
    for ref in assigned:
        if ref not in target_memories:
            findings.append(dict(code="ASSIGNED_NOT_TARGET", memoryRef=ref))
    return dict(status=_verdict(findings, []), findings=findings, unknowns=[])


def check_memory_test_expectations(expectations, repair_policy=None):
    """expectations: {event: expectation|None} for start/done/fail/repair/recovery_init; each is its own expectation.
    repair_policy 'none' makes repair not applicable; None leaves its applicability unknown."""
    findings, unknowns, per_event, seen = [], [], {}, {}
    for event in MEMORY_EVENTS:
        value = expectations.get(event)
        if event == "repair" and repair_policy == "none":
            per_event[event] = "not_applicable"
        elif value is None:
            code = "REPAIR_APPLICABILITY_UNKNOWN" if event == "repair" and repair_policy is None else "EXPECTATION_MISSING"
            unknowns.append(dict(code=code, event=event))
            per_event[event] = UNKNOWN
        else:
            per_event[event] = OK
        if value is not None:
            if repr(value) in seen:
                findings.append(dict(code="EVENTS_NOT_DISTINGUISHED", events=[seen[repr(value)], event]))
            seen[repr(value)] = event
    return dict(status=_verdict(findings, unknowns), findings=findings, unknowns=unknowns, events=per_event)


def memory_result(started, done, fail):
    """FAIL and not-run are different: not run is never reported as pass or fail."""
    started, done, fail = _flag(started, "started"), _flag(done, "done"), _flag(fail, "fail")
    if started is None:
        return UNKNOWN
    if not started:
        return "not_run"
    if done is None:
        return UNKNOWN
    if not done:
        return "incomplete"
    if fail is None:
        return UNKNOWN
    return "fail" if fail else "pass"


def keep_coverage_separate(records):
    """records: [{kind: 'atpg'|'functional', value}]. Returns per-kind groups; unknown kinds are not folded into
    functional coverage, and no combined number is ever produced."""
    groups, unknowns = {"atpg": [], "functional": []}, []
    for record in records:
        if record.get("kind") in groups:
            groups[record["kind"]].append(record)
        else:
            unknowns.append(dict(code="COVERAGE_KIND_UNKNOWN", record=record))
    return dict(status=UNKNOWN if unknowns else OK, groups=groups, unknowns=unknowns)


def check_atpg_config(evidence_config, current_config):
    """Old ATPG evidence for a different configuration is stale, not a current pass (DFT-D05)."""
    if evidence_config is None or current_config is None:
        return UNKNOWN
    return OK if evidence_config == current_config else "stale"
