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


def _marker(value):
    """Undetermined marker ({"status": ...}) from the loader: a status, never a value."""
    return isinstance(value, dict) and "status" in value


def _shown(value):
    return "unknown" if _marker(value) else value


def _flag(value, name):
    if _marker(value):
        return None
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
        valid = lambda v: (isinstance(v, str) and bool(v)) or (isinstance(v, list) and bool(v) and all(isinstance(x, str) and x for x in v))
        if not valid(test) or not valid(func):
            unknowns.append(dict(code=f"{code}_UNDEFINED", key=key))   # undefined is not "same" and not empty
        else:
            test, func = [test] if isinstance(test, str) else test, [func] if isinstance(func, str) else func
            if set(test) != set(func):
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
        return UNKNOWN if pulse is True else "shift"
    if pulse is None:
        return UNKNOWN
    return "capture" if pulse else "idle"


def check_scan_phases(phase_expectations):
    """{'shift': expectation|None, 'capture': expectation|None}: both must be defined and distinct."""
    findings, unknowns = [], []
    shift, capture = (None if _marker(v) else v for v in (phase_expectations.get("shift"), phase_expectations.get("capture")))
    for name, value in (("shift", shift), ("capture", capture)):
        if value is None:
            unknowns.append(dict(code="PHASE_EXPECTATION_MISSING", phase=name))
    if shift is not None and shift == capture:
        findings.append(dict(code="PHASES_NOT_DISTINGUISHED"))
    return dict(status=_verdict(findings, unknowns), findings=findings, unknowns=unknowns)


def check_memory_assignment(target_memories, assignments):
    """target_memories: [memoryRef]|None. assignments: [{memoryRef, algorithmRef}]|None (MemoryTest records)."""
    if _marker(target_memories) or _marker(assignments) or target_memories is None or assignments is None:
        return dict(status=UNKNOWN, findings=[], unknowns=[dict(code="MEMORY_LIST_UNDEFINED")])
    findings, unknowns, assigned = [], [], {}
    for item in assignments:
        ref = item.get("memoryRef")
        if _marker(ref) or not isinstance(ref, str) or not ref:
            unknowns.append(dict(code="ASSIGNMENT_REF_UNKNOWN"))
            continue
        if ref in assigned:
            findings.append(dict(code="DUPLICATE_ASSIGNMENT", memoryRef=ref))
        assigned[ref] = item
    targets = []
    for ref in target_memories:
        if _marker(ref) or not isinstance(ref, str) or not ref:
            unknowns.append(dict(code="TARGET_MEMORY_UNKNOWN"))
            continue
        targets.append(ref)
        if ref not in assigned:
            if unknowns:
                unknowns.append(dict(code="UNASSIGNED_UNDETERMINED", memoryRef=ref))
            else:
                findings.append(dict(code="UNASSIGNED_MEMORY", memoryRef=ref))
        elif _marker(assigned[ref].get("algorithmRef")):
            unknowns.append(dict(code="ALGORITHM_UNKNOWN", memoryRef=ref))
        elif not assigned[ref].get("algorithmRef"):
            findings.append(dict(code="NO_ALGORITHM", memoryRef=ref))
    for ref in assigned:
        if ref not in targets:
            findings.append(dict(code="ASSIGNED_NOT_TARGET", memoryRef=ref))
    return dict(status=_verdict(findings, unknowns), findings=findings, unknowns=unknowns)


def check_memory_test_expectations(expectations, repair_policy=None):
    """expectations: {event: expectation|None} for start/done/fail/repair/recovery_init; each is its own expectation.
    repair_policy 'none' makes repair not applicable; None leaves its applicability unknown."""
    findings, unknowns, per_event, seen = [], [], {}, {}
    if _marker(repair_policy):
        repair_policy = None
    for event in MEMORY_EVENTS:
        value = None if _marker(expectations.get(event)) else expectations.get(event)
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
        if done is True or fail is True:
            return UNKNOWN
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
        kind = record.get("kind")
        if isinstance(kind, str) and kind in groups:
            groups[kind].append(record)
        else:
            unknowns.append(dict(code="COVERAGE_KIND_UNKNOWN", record=record))
    return dict(status=UNKNOWN if unknowns else OK, groups=groups, unknowns=unknowns)


def check_atpg_config(evidence_config, current_config):
    """Old ATPG evidence for a different configuration is stale, not a current pass (DFT-D05)."""
    if _marker(evidence_config) or _marker(current_config) or evidence_config is None or current_config is None:
        return UNKNOWN
    return OK if evidence_config == current_config else "stale"


# --- GUI contract (docs/49 §9.4) ---
# DFT/Scan/MBIST GUI contract (docs/49 §9.4, §9.2). CANDIDATE: docs/49 §8 leaves schema/API undecided, so this is a
# library only and adds no schema/OpenAPI type. Judgement lives here; the viewer only renders these results.
#
# Nothing is inferred: a missing field is `unknown` (never 0/empty/pass), an unassigned memory is not 'out of scope', a
# not-run test is not FAIL, and external ATPG/MBIST evidence taken under another profile/snapshot is `stale`, never a
# current pass.
# 

RESULTS = ("pass", "fail", "notRun", "outOfScope")
MODE_KINDS = ("functional", "test")
PHASES = ("shift", "capture")


def _label(rec):
    return {k: rec[k] for k in ("id", "anchorRef", "span") if k in rec}


def _present(value):
    return not _marker(value) and value not in (None, "", [], {})


def _ids(records, findings, kind):
    seen = {}
    for rec in records:
        rid = rec.get("id")
        if not isinstance(rid, str) or not rid:
            findings.append(dict(code="MISSING_ID", kind=kind, **_label(rec)))
        elif rid in seen:
            findings.append(dict(code="DUPLICATE_ID", kind=kind, id=rid))
        seen[rid] = rec
    return seen


def mode_table(modes):
    """Rows for the mode table plus findings. Absent entry/exit/clock/reset/scan-enable -> 'unknown', not empty."""
    findings, rows = [], []
    _ids(modes, findings, "mode")
    for mode in modes:
        row = dict(_label(mode), kind=mode.get("kind"))
        row["allowedFunctionalOperations"] = (_shown(mode["allowedFunctionalOperations"])
                                              if "allowedFunctionalOperations" in mode else UNKNOWN)
        if mode.get("kind") not in MODE_KINDS:
            findings.append(dict(code="MODE_KIND_UNKNOWN", **_label(mode)))
        for key in ("entryConditions", "exitConditions", "clockRefs", "resetRules", "scanEnableRule"):
            if _present(mode.get(key)):
                row[key] = mode[key]
            else:
                row[key] = "unknown"
                findings.append(dict(code=key.upper() + "_UNKNOWN", **_label(mode)))
        rows.append(row)
    kinds = {m.get("kind") for m in modes}
    if set(MODE_KINDS) <= kinds:
        for a in modes:
            for b in modes:
                ea, eb = a.get("entryConditions"), b.get("entryConditions")
                if a.get("kind") == "functional" and b.get("kind") == "test" and _present(ea) and ea == eb:
                    findings.append(dict(code="MODE_ENTRY_CONFLICT", id=a.get("id"), other=b.get("id")))
        if not any(_present(m.get("exclusiveWith")) for m in modes):
            findings.append(dict(code="MODE_EXCLUSIVITY_UNKNOWN"))     # no declared rule: not assumed exclusive
    return dict(rows=rows, findings=findings)


def chain_list(chains, modes):
    findings, rows = [], []
    _ids(chains, findings, "chain")
    mode_ids = {m.get("id") for m in modes}
    owner = {}
    for chain in chains:
        elements = chain.get("orderedElementRefs")
        row = dict(_label(chain), modeRef=_shown(chain.get("modeRef")),
                   clockDomainRef=chain["clockDomainRef"] if _present(chain.get("clockDomainRef")) else "unknown",
                   elementCount=len(elements) if isinstance(elements, list) else "unknown")
        if not isinstance(elements, list) or not elements:
            findings.append(dict(code="CHAIN_ELEMENTS_UNKNOWN", **_label(chain)))
        else:
            for element in elements:
                if element in owner and owner[element] != chain.get("id"):
                    findings.append(dict(code="ELEMENT_IN_MULTIPLE_CHAINS", element=element, id=chain.get("id"),
                                         other=owner[element]))
                owner.setdefault(element, chain.get("id"))
        if not _present(chain.get("clockDomainRef")):
            findings.append(dict(code="CHAIN_CLOCK_UNKNOWN", **_label(chain)))
        if _marker(chain.get("modeRef")) or chain.get("modeRef") not in mode_ids:
            findings.append(dict(code="CHAIN_MODE_MISSING", **_label(chain), modeRef=_shown(chain.get("modeRef"))))
        phases = chain.get("phases")
        if phases is None:
            row["phases"] = "unknown"
        else:
            if not isinstance(phases, list) or set(phases) != set(PHASES) or len(phases) != 2:
                findings.append(dict(code="CHAIN_PHASE_NOT_SEPARATED", **_label(chain)))
            row["phases"] = phases
        rows.append(row)
    return dict(rows=rows, findings=findings)


def memory_assignment(memories, tests):
    """DFT-D01: a memory without an MBIST test is 'unassigned' unless it declares outOfScope explicitly."""
    findings, rows = [], []
    _ids(memories, findings, "memory")
    by_memory = {}
    for test in tests:
        if not _marker(test.get("memoryRef")):
            by_memory.setdefault(test.get("memoryRef"), []).append(test)
    known = {m.get("id") for m in memories}
    for mem in memories:
        assigned = by_memory.get(mem.get("id"), [])
        if assigned:
            status = "assigned"
        elif mem.get("outOfScope") is True:
            if _exclusion_basis(mem):
                status = "outOfScope"
            else:
                status = "unknown"
                findings.append(dict(code="MEMORY_EXCLUSION_UNSUPPORTED", **_label(mem)))
        else:
            status = "unassigned"
            findings.append(dict(code="MEMORY_UNASSIGNED", **_label(mem)))
        row = dict(_label(mem), status=status, testRefs=[t.get("id") for t in assigned],
                   repairPolicies=[_shown(t.get("repairPolicy")) if _present(t.get("repairPolicy")) else "unknown"
                                   for t in assigned])
        # Preserve explicitly supplied navigation evidence without choosing one
        # test over another when a memory has multiple assignments.
        for key in ("rtlAnchorRef", "patternAnchorRef"):
            refs = list(dict.fromkeys(t[key] for t in assigned
                                      if isinstance(t.get(key), str) and t[key].strip()))
            if refs:
                row[key + "s"] = refs
                if len(refs) == 1:
                    row[key] = refs[0]
        if status == "outOfScope":
            row.update(exclusionReason=mem["outOfScopeReason"], anchorRef=mem["sourceAnchorRefs"][0])
        rows.append(row)
    for test in tests:
        if _marker(test.get("memoryRef")):
            findings.append(dict(code="TEST_MEMORY_UNKNOWN", **_label(test)))
        elif test.get("memoryRef") not in known:
            findings.append(dict(code="TEST_MEMORY_MISSING", **_label(test), memoryRef=test.get("memoryRef")))
        for key in ("algorithmRef", "startEvent", "doneEvent", "resultRule"):
            if not _present(test.get(key)):
                findings.append(dict(code=key.upper() + "_UNKNOWN", **_label(test)))
    return dict(rows=rows, findings=findings)


def _exclusion_basis(record):
    reason = record.get("outOfScopeReason")
    refs = record.get("sourceAnchorRefs")
    return (isinstance(reason, str) and bool(reason.strip()) and isinstance(refs, list)
            and bool(refs) and all(isinstance(r, str) and r for r in refs))


def external_report(tests, report, profile, snapshot):
    """Compare an external DFT report with the plan. Stale/mismatched evidence is never current; absent = notRun."""
    findings, rows = [], []
    results, duplicate = {}, set()
    entries = (report or {}).get("results", [])
    if not isinstance(entries, list):
        raise ValueError("report results must be a list")
    for r in entries:
        if not isinstance(r, dict) or not isinstance(r.get("testRef"), str) or not r["testRef"]:
            findings.append(dict(code="REPORT_TEST_REF_UNKNOWN"))
            continue
        ref = r["testRef"]
        if ref in results:
            duplicate.add(ref)
            findings.append(dict(code="REPORT_DUPLICATE_RESULT", testRef=ref))
        results[ref] = r
    for test in tests:
        res = results.get(test.get("id"))
        applicable = "not_applicable" if test.get("outOfScope") is True and _exclusion_basis(test) else "unknown"
        row = dict(_label(test), memoryRef=test.get("memoryRef"), applicability=applicable, execution="unknown")
        if applicable == "not_applicable":
            row.update(exclusionReason=test["outOfScopeReason"], anchorRef=test["sourceAnchorRefs"][0])
        if test.get("id") in duplicate:
            row["result"] = "unknown"
        elif res is None:
            row["result"] = "notRun"
            row["execution"] = "notRecorded"
        elif res.get("result") not in RESULTS:
            row["result"] = "unknown"
            findings.append(dict(code="REPORT_RESULT_UNKNOWN", **_label(test)))
        elif not profile or not snapshot or not res.get("profile") or not res.get("snapshot"):
            row["result"] = "unknown"
            findings.append(dict(code="REPORT_SCOPE_UNKNOWN", **_label(test)))
        elif res.get("profile") != profile or res.get("snapshot") != snapshot:
            row["result"] = "stale"
            row["execution"] = "stale"
            row["reportedResult"] = res["result"]
            if isinstance(res.get("anchorRef"), str) and res["anchorRef"].strip():
                row["reportAnchorRef"] = res["anchorRef"]
            findings.append(dict(code="REPORT_STALE", **_label(test), profile=res.get("profile"),
                                 snapshot=res.get("snapshot")))
        else:
            row["result"] = res["result"]
            if res["result"] == "outOfScope":
                if _exclusion_basis(res):
                    row["applicability"] = "not_applicable"
                    row["execution"] = "notRecorded"
                    row["exclusionReason"] = res["outOfScopeReason"]
                    row["sourceAnchorRefs"] = res["sourceAnchorRefs"]
                    row["anchorRef"] = res["sourceAnchorRefs"][0]
                else:
                    row["result"] = "unknown"
                    findings.append(dict(code="REPORT_EXCLUSION_UNSUPPORTED", **_label(test)))
            else:
                row["execution"] = "notRun" if res["result"] == "notRun" else "recorded"
                if row["execution"] == "recorded" and applicable == "not_applicable":
                    findings.append(dict(code="REPORT_APPLICABILITY_CONFLICT", **_label(test)))
            if isinstance(res.get("anchorRef"), str) and res["anchorRef"].strip():
                row["reportAnchorRef"] = res["anchorRef"]
        rows.append(row)
    planned = {t.get("id") for t in tests}
    for ref in results:
        if ref not in planned:
            findings.append(dict(code="REPORT_TEST_UNPLANNED", testRef=ref))
    return dict(rows=rows, findings=findings)


def build_view(contract, report, profile, snapshot):
    """Snapshot/profile-pinned payload for the viewer. A request for another profile/snapshot is rejected."""
    if contract.get("profile") != profile or contract.get("snapshot") != snapshot:
        raise ValueError("contract profile/snapshot does not match the requested version")
    modes, tests = contract.get("modes", []), contract.get("memoryTests", [])
    return dict(profile=profile, snapshot=snapshot,
                modes=mode_table(modes), chains=chain_list(contract.get("chains", []), modes),
                memories=memory_assignment(contract.get("memories", []), tests),
                report=external_report(tests, report, profile, snapshot))
