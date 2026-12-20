"""Clock / reset domain and crossing classification (L10 / REM-040, docs/40 §2-§4, §8.2, §8.5 CRD-D01..D05).

CANDIDATE contract: docs/40 §8 is an unadopted extension proposal, so this is a library with no schema/API/DB/GUI link.
Domains and resets are kept apart. Nothing is inferred: an equal frequency is not synchronous, a synchronizer's stage count
is not a safety verdict, a missing pulse width means 'unknown', and a reset release into a stopped clock is never 'done'.
Every finding carries the anchorRef of the record it came from so a diagnostic returns to its source text.
"""

RELATIONS = ("synchronous", "asynchronous", "unknown")


def _ref(record):
    return {key: record[key] for key in ("id", "anchorRef") if key in record}


def relation(clocks, relations, a, b, mode=None):
    """Declared relation of two clocks in a mode. Same clock is synchronous; frequency alone never decides."""
    if a == b:
        return dict(relation="synchronous", basis="same_clock")
    for item in relations:
        if {item.get("a"), item.get("b")} == {a, b} and item.get("mode") in (mode, None):
            if item.get("relation") not in RELATIONS:
                return dict(relation="unknown", basis="unrecognised_relation", **_ref(item))
            return dict(relation=item["relation"], basis="declared", **_ref(item))
    same_frequency = (clocks.get(a) or {}).get("frequencyHz") is not None and \
        (clocks.get(a) or {}).get("frequencyHz") == (clocks.get(b) or {}).get("frequencyHz")
    return dict(relation="unknown", basis="same_frequency_not_evidence" if same_frequency else "undeclared")


def check_crossing(crossing, clocks, relations, *, mode=None):
    """Findings for one declared crossing; never a safety proof."""
    findings, label = [], _ref(crossing)
    rel = relation(clocks, relations, crossing.get("sourceClock"), crossing.get("destClock"), mode)
    if rel["relation"] == "synchronous":
        return [dict(code="SYNCHRONOUS_DOMAINS", relation=rel, **label)]
    if rel["relation"] == "unknown":
        findings.append(dict(code="RELATION_UNKNOWN", relation=rel, **label))
    kind, stages, spec = crossing.get("transfer"), crossing.get("syncStages"), crossing.get("specifiedStages")
    if kind not in ("level", "pulse", "handshake", "gray", "async_fifo", "multibit"):
        findings.append(dict(code="TRANSFER_KIND_UNKNOWN", **label))
    if spec is not None and stages is not None and stages != spec:
        findings.append(dict(code="STAGE_MISMATCH", specified=spec, structural=stages, **label))   # 2- vs 3-FF is a spec choice
    if stages is None:
        findings.append(dict(code="STAGES_UNKNOWN", **label))
    if kind == "pulse" and crossing.get("minPulseWidth") is None:
        findings.append(dict(code="PULSE_TRANSFER_UNGUARANTEED", reason="source minimum pulse width is not specified", **label))
    if kind == "multibit" and not crossing.get("coherent"):
        findings.append(dict(code="MULTIBIT_INDEPENDENT_SYNC", reason="independent per-bit sync does not give a coherent transfer", **label))
    if crossing.get("reconvergent"):
        findings.append(dict(code="RECONVERGENCE_CANDIDATE", **label))
    return findings


def check_reset_release(reset, clocks, *, destination_clock_running):
    """A reset release is complete only on an edge of its target clock; with the clock stopped the result is unknown."""
    label = _ref(reset)
    if reset.get("polarity") not in ("active_high", "active_low"):
        return [dict(code="POLARITY_UNKNOWN", **label)]
    if destination_clock_running is None:
        return [dict(code="RELEASE_UNKNOWN", reason="clock state not given", **label)]
    if not destination_clock_running:
        return [dict(code="RELEASE_PENDING_CLOCK_STOPPED",
                     reason="synchronous release completes on a target clock edge; not inferred while the clock is stopped", **label)]
    stages = reset.get("syncStages")
    if not isinstance(stages, int) or isinstance(stages, bool) or stages < 1:
        return [dict(code="RELEASE_STAGES_UNKNOWN", **label)]
    return [dict(code="RELEASE_AFTER_EDGES", edges=stages, **label)]


def check_evidence(waiver, *, snapshot, mode, today):
    """CRD-D05: a waiver counts only for the exact snapshot, mode and a not-yet-expired date."""
    label = _ref(waiver)
    problems = []
    if waiver.get("snapshotId") != snapshot:
        problems.append("SNAPSHOT_MISMATCH")
    if waiver.get("mode") != mode:
        problems.append("MODE_MISMATCH")
    expires = waiver.get("expires")
    if not isinstance(expires, str) or not isinstance(today, str):
        problems.append("EXPIRY_UNKNOWN")
    elif expires < today:                                   # ISO dates compare as strings
        problems.append("EXPIRED")
    return dict(valid=not problems, problems=problems, **label)


def import_status(report_imported, analysis_ran, diagnostics):
    """Importing a SARIF/CDC report is not the analysis succeeding, and neither is a safety statement."""
    return dict(imported=bool(report_imported), analysisSucceeded=analysis_ran if isinstance(analysis_ran, bool) else None,
                diagnosticCount=len(diagnostics), safetyClaim="none")
