"""Clock / reset domain and crossing classification (L10 / REM-040, docs/40 §2-§4, §8.2, §8.5 CRD-D01..D05).

CANDIDATE contract: docs/40 §8 is an unadopted extension proposal, so this is a library with no schema/API/DB/GUI link.
Domains and resets are kept apart. Nothing is inferred: an equal frequency is not synchronous, a synchronizer's stage count
is not a safety verdict, a missing pulse width means 'unknown', and a reset release into a stopped clock is never 'done'.
Every finding carries the anchorRef of the record it came from so a diagnostic returns to its source text.
"""

RELATIONS = ("synchronous", "asynchronous", "unknown")
TRANSFERS = ("level", "pulse", "handshake", "gray", "async_fifo", "multibit")


def _ref(record):
    return {key: record[key] for key in ("id", "anchorRef") if key in record} if isinstance(record, dict) else {}


def _name(value):
    return isinstance(value, str) and bool(value)


def _count(value):
    return type(value) is int and value >= 1


def relation(clocks, relations, a, b, mode=None):
    """Declared relation of two clocks in a mode, or 'unknown'. Missing clock names, malformed or conflicting declarations
    and an equal frequency are all 'unknown' (never guessed). Declarations for this mode and for no mode are read together; disagreement is 'unknown', no priority is assumed."""
    if not (_name(a) and _name(b)):
        return dict(relation="unknown", basis="clock_missing")
    if a == b:
        return dict(relation="synchronous", basis="same_clock")
    clocks = clocks if isinstance(clocks, dict) else {}
    rows = [r for r in (relations if isinstance(relations, (list, tuple)) else ()) if isinstance(r, dict)
            and _name(r.get("a")) and _name(r.get("b")) and {r["a"], r["b"]} == {a, b}]
    hits = [r for r in rows if r.get("mode") in (mode, None)]
    if hits:
        kinds = {r.get("relation") for r in hits}
        if len(kinds) > 1:
            return dict(relation="unknown", basis="conflicting_declarations", ids=sorted(str(r.get("id")) for r in hits))
        item = hits[0]
        if item.get("relation") not in RELATIONS:
            return dict(relation="unknown", basis="unrecognised_relation", **_ref(item))
        return dict(relation=item["relation"], basis="declared", **_ref(item))
    fa, fb = (clocks.get(a) or {}).get("frequencyHz") if isinstance(clocks.get(a), dict) else None, \
        (clocks.get(b) or {}).get("frequencyHz") if isinstance(clocks.get(b), dict) else None
    same_frequency = type(fa) in (int, float) and fa > 0 and fa == fb
    return dict(relation="unknown", basis="same_frequency_not_evidence" if same_frequency else "undeclared")


def check_crossing(crossing, clocks, relations, *, mode=None):
    """Findings for one declared crossing; never a safety proof."""
    crossing = crossing if isinstance(crossing, dict) else {}
    findings, label = [], _ref(crossing)
    rel = relation(clocks, relations, crossing.get("sourceClock"), crossing.get("destClock"), mode)
    kind, stages, spec = crossing.get("transfer"), crossing.get("syncStages"), crossing.get("specifiedStages")
    if rel["relation"] == "synchronous":
        findings.append(dict(code="SYNCHRONOUS_DOMAINS", relation=rel, **label))
        if crossing.get("reconvergent"):                      # reconvergence is judged apart from the domain relation
            findings.append(dict(code="RECONVERGENCE_CANDIDATE", **label))
        return findings
    if rel["relation"] == "unknown":
        findings.append(dict(code="RELATION_UNKNOWN", relation=rel, **label))
    if kind not in TRANSFERS:
        findings.append(dict(code="TRANSFER_KIND_UNKNOWN", **label))
    if not _count(stages):
        findings.append(dict(code="STAGES_UNKNOWN", **label))
    elif _count(spec) and stages != spec:
        findings.append(dict(code="STAGE_MISMATCH", specified=spec, structural=stages, **label))   # 2- vs 3-FF is a spec choice
    if kind == "pulse" and not (type(crossing.get("minPulseWidth")) in (int, float) and crossing["minPulseWidth"] > 0):
        findings.append(dict(code="PULSE_TRANSFER_UNGUARANTEED", reason="source minimum pulse width is not specified", **label))
    if kind == "multibit" and crossing.get("coherent") is not True:
        findings.append(dict(code="MULTIBIT_INDEPENDENT_SYNC", reason="independent per-bit sync does not give a coherent transfer", **label))
    if crossing.get("reconvergent"):
        findings.append(dict(code="RECONVERGENCE_CANDIDATE", **label))
    return findings


def check_reset_release(reset, clocks, *, destination_clock_running):
    """A reset release is complete only on an edge of its target clock; with the clock stopped the result is unknown.
    Only a real boolean says whether the clock runs; anything else is 'not given'."""
    reset = reset if isinstance(reset, dict) else {}
    label = _ref(reset)
    if reset.get("polarity") not in ("active_high", "active_low"):
        return [dict(code="POLARITY_UNKNOWN", **label)]
    if type(destination_clock_running) is not bool:
        return [dict(code="RELEASE_UNKNOWN", reason="clock state not given", **label)]
    if not destination_clock_running:
        return [dict(code="RELEASE_PENDING_CLOCK_STOPPED",
                     reason="synchronous release completes on a target clock edge; not inferred while the clock is stopped", **label)]
    if not _count(reset.get("syncStages")):
        return [dict(code="RELEASE_STAGES_UNKNOWN", **label)]
    return [dict(code="RELEASE_AFTER_EDGES", edges=reset["syncStages"], **label)]


def check_release_order(resets):
    """CRD-AT-04: resets feeding one destination clock need a declared, distinct release order; otherwise it is unknown."""
    groups = {}
    for reset in (resets if isinstance(resets, (list, tuple)) else ()):
        if isinstance(reset, dict) and _name(reset.get("destClock")):
            groups.setdefault(reset["destClock"], []).append(reset)
    findings = []
    for dest, group in sorted(groups.items()):
        if len(group) < 2:
            continue
        orders = [r.get("releaseOrder") for r in group]
        if any(type(o) is not int or o < 1 for o in orders) or len(set(orders)) != len(orders):
            findings.append(dict(code="RELEASE_ORDER_UNKNOWN", destClock=dest,
                                 ids=sorted(str(r.get("id")) for r in group)))
    return findings


def _date(value):
    """A strict YYYY-MM-DD date, or None."""
    from datetime import date
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def check_evidence(waiver, *, snapshot, mode, today):
    """CRD-D05: a waiver counts only for the exact snapshot and mode and strictly before the day after its expiry.
    A missing snapshot/mode never matches, and dates must be strict YYYY-MM-DD."""
    waiver = waiver if isinstance(waiver, dict) else {}
    label = _ref(waiver)
    problems = []
    if not _name(snapshot) or waiver.get("snapshotId") != snapshot:
        problems.append("SNAPSHOT_MISMATCH")
    if not _name(mode) or waiver.get("mode") != mode:
        problems.append("MODE_MISMATCH")
    expires, now = _date(waiver.get("expires")), _date(today)
    if expires is None or now is None:
        problems.append("EXPIRY_UNKNOWN")
    elif expires < now:
        problems.append("EXPIRED")
    return dict(valid=not problems, problems=problems, **label)


def import_status(report_imported, analysis_ran, diagnostics):
    """Importing a SARIF/CDC report is not the analysis succeeding, and neither is a safety statement."""
    count = len(diagnostics) if isinstance(diagnostics, (list, tuple)) else 0
    return dict(imported=report_imported is True, analysisSucceeded=analysis_ran if isinstance(analysis_ran, bool) else None,
                diagnosticCount=count, safetyClaim="none")


def cycle_ref(clock, cycle):
    """A cycle number only means something on its own clock; the reference always carries that clock."""
    return dict(clock=clock, cycle=cycle) if _name(clock) and type(cycle) is int and cycle >= 0 else None


def compare_cycles(a, b):
    """Cycles of different clocks have no common time base, so they are never compared or equated (docs/40 §8.4)."""
    if not (isinstance(a, dict) and isinstance(b, dict) and _name(a.get("clock")) and _name(b.get("clock"))):
        return dict(comparable=False, reason="cycle_reference_missing")
    if a["clock"] != b["clock"]:
        return dict(comparable=False, reason="different_clock_domains")
    return dict(comparable=True, order=(a["cycle"] > b["cycle"]) - (a["cycle"] < b["cycle"]))


_LINKS = ("circuit", "sdc", "source", "evidence")


def build_matrix(clocks, relations, crossings, *, mode=None):
    """Domain matrix -> crossings -> circuit/SDC/source/evidence links for the viewer, from the same Core checks.
    A link the record does not declare stays None (shown as unlinked, never filled in). No verdict is produced."""
    crossings = [c for c in (crossings if isinstance(crossings, (list, tuple)) else ()) if isinstance(c, dict)]
    names = sorted({c[k] for c in crossings for k in ("sourceClock", "destClock") if _name(c.get(k))}
                   | {n for n in (clocks if isinstance(clocks, dict) else {}) if _name(n)})
    cells, rows = {}, []
    for c in crossings:
        findings = check_crossing(c, clocks, relations, mode=mode)
        rel = relation(clocks, relations, c.get("sourceClock"), c.get("destClock"), mode)
        links = {k: c.get(k + "Ref") if _name(c.get(k + "Ref")) else None for k in _LINKS}
        row = dict(id=c.get("id"), anchorRef=c.get("anchorRef"), sourceClock=c.get("sourceClock"), destClock=c.get("destClock"),
                   relation=rel["relation"], findings=findings, links=links)
        rows.append(row)
        cells.setdefault((c.get("sourceClock"), c.get("destClock")), []).append(row)
    matrix = [dict(source=s, dest=d, relation=r[0]["relation"] if len({x["relation"] for x in r}) == 1 else "unknown",
                   crossingIds=[x["id"] for x in r],
                   findingCodes=sorted({f["code"] for x in r for f in x["findings"]}))
              for (s, d), r in sorted(cells.items(), key=lambda kv: tuple(str(x) for x in kv[0]))]
    return dict(mode=mode, domains=names, cells=matrix, crossings=rows, commonCycle=False)
