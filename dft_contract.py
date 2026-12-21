"""DFT/Scan/MBIST GUI contract (docs/49 §9.4, §9.2). CANDIDATE: docs/49 §8 leaves schema/API undecided, so this is a
library only and adds no schema/OpenAPI type. Judgement lives here; the viewer only renders these results.

Nothing is inferred: a missing field is `unknown` (never 0/empty/pass), an unassigned memory is not 'out of scope', a
not-run test is not FAIL, and external ATPG/MBIST evidence taken under another profile/snapshot is `stale`, never a
current pass.
"""

RESULTS = ("pass", "fail", "notRun", "outOfScope")
MODE_KINDS = ("functional", "test")
PHASES = ("shift", "capture")


def _label(rec):
    return {k: rec[k] for k in ("id", "anchorRef", "span") if k in rec}


def _present(value):
    return value not in (None, "", [], {})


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
        row = dict(_label(chain), modeRef=chain.get("modeRef"), clockDomainRef=chain.get("clockDomainRef") or "unknown",
                   elementCount=len(elements) if isinstance(elements, list) else "unknown")
        if not isinstance(elements, list) or not elements:
            findings.append(dict(code="CHAIN_ELEMENTS_UNKNOWN", **_label(chain)))
        else:
            for element in elements:
                if element in owner and owner[element] != chain.get("id"):
                    findings.append(dict(code="ELEMENT_IN_MULTIPLE_CHAINS", element=element, id=chain.get("id"),
                                         other=owner[element]))
                owner.setdefault(element, chain.get("id"))
        if not chain.get("clockDomainRef"):
            findings.append(dict(code="CHAIN_CLOCK_UNKNOWN", **_label(chain)))
        if chain.get("modeRef") not in mode_ids:
            findings.append(dict(code="CHAIN_MODE_MISSING", **_label(chain), modeRef=chain.get("modeRef")))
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
        by_memory.setdefault(test.get("memoryRef"), []).append(test)
    known = {m.get("id") for m in memories}
    for mem in memories:
        assigned = by_memory.get(mem.get("id"), [])
        if assigned:
            status = "assigned"
        elif mem.get("outOfScope") is True:
            status = "outOfScope"
        else:
            status = "unassigned"
            findings.append(dict(code="MEMORY_UNASSIGNED", **_label(mem)))
        rows.append(dict(_label(mem), status=status, testRefs=[t.get("id") for t in assigned]))
    for test in tests:
        if test.get("memoryRef") not in known:
            findings.append(dict(code="TEST_MEMORY_MISSING", **_label(test), memoryRef=test.get("memoryRef")))
        for key in ("algorithmRef", "startEvent", "doneEvent", "resultRule"):
            if not _present(test.get(key)):
                findings.append(dict(code=key.upper() + "_UNKNOWN", **_label(test)))
    return dict(rows=rows, findings=findings)


def external_report(tests, report, profile, snapshot):
    """Compare an external DFT report with the plan. Stale/mismatched evidence is never current; absent = notRun."""
    findings, rows = [], []
    results = {r.get("testRef"): r for r in (report or {}).get("results", [])}
    for test in tests:
        res = results.get(test.get("id"))
        row = dict(_label(test), memoryRef=test.get("memoryRef"))
        if res is None:
            row["result"] = "notRun"
        elif res.get("result") not in RESULTS:
            row["result"] = "unknown"
            findings.append(dict(code="REPORT_RESULT_UNKNOWN", **_label(test)))
        elif res.get("profile") != profile or res.get("snapshot") != snapshot:
            row["result"] = "stale"
            row["reportedResult"] = res["result"]
            findings.append(dict(code="REPORT_STALE", **_label(test), profile=res.get("profile"),
                                 snapshot=res.get("snapshot")))
        else:
            row["result"] = res["result"]
            if "anchorRef" in res:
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
