"""Fixed-coordinate DUT event matching for EXT-130, read-only and synthetic-ready."""
from sael.analysis.stimulus_conformance import PHASES, evaluate, _key, _valid_cell, _is_int

EVENTS = {"present": "presented", "accept": "accepted", "reject": "rejected", "timeout": "timeout"}


def match_events(plan, observations, manifest):
    """Match explicit event records within one pinned run and observation binding.

    The caller supplies resolved DUT observations. No waveform is inferred from
    a driver log, and a matched stimulus does not imply a DUT checkpoint pass.
    """
    def result(status, reason, diagnostics=()):
        return dict(status=status, reason=reason, diagnostics=list(diagnostics),
                    checkpointStatus="not_evaluated", approvable=False)

    def valid_cell(value):
        return isinstance(value, dict) and isinstance(value.get("phase"), str) and _valid_cell(value)

    if not isinstance(manifest, dict) or not all(isinstance(manifest.get(k), str) and manifest[k].strip()
            for k in ("runId", "scopeDigest", "bindingDigest")):
        return result("unknown", "manifest_unresolved")
    if manifest.get("current") is not True:
        return result("stale", "manifest_stale")
    if not isinstance(plan, list) or not plan or not isinstance(observations, list):
        return result("error", "invalid_inputs")
    if any(not valid_cell(p) or not isinstance(p.get("kind", "present"), str) or p.get("kind", "present") not in EVENTS or
           ("value" in p and not _is_int(p["value"])) or
           (p.get("kind", "present") in ("present", "accept") and not _is_int(p.get("value"))) or
           not isinstance(p.get("id"), str) or not p["id"] for p in plan):
        return result("error", "invalid_plan")
    ids = {p["id"] for p in plan}
    if len(ids) != len(plan):
        return result("conflict", "duplicate_plan_id")
    by_id, index = {}, {}
    for o in observations:
        if (not valid_cell(o) or not isinstance(o.get("eventRef"), str) or not o["eventRef"] or
                o.get("eventKind") not in EVENTS.values() or o.get("quality") != "known" or
                not isinstance(o.get("sourceRef"), str) or not o["sourceRef"].strip()):
            return result("unknown", "observation_unresolved")
        source_kind = {"presented": "dut_input", "accepted": "dut_operation",
                       "rejected": "dut_operation", "timeout": "operation_monitor"}
        if o.get("sourceKind") != source_kind[o["eventKind"]]:
            return result("unknown", "dut_observation_unconfirmed")
        if any(o.get(k) != manifest[k] for k in ("runId", "scopeDigest", "bindingDigest")):
            return result("conflict", "observation_scope_differs")
        if o["eventRef"] in by_id:
            if by_id[o["eventRef"]] != o:
                return result("conflict", "event_ref_conflict")
            continue
        by_id[o["eventRef"]] = o
        index.setdefault(_key(o), []).append(o)

    diagnostics, mappings, consumed = [], {}, set()
    for p in plan:
        events = index.get(_key(p), [])
        if p.get("transactionRef") is not None:
            events = [e for e in events if e.get("transactionRef") == p["transactionRef"]]
        kind = p.get("kind", "present")
        wanted = [e for e in events if e["eventKind"] == EVENTS[kind]]
        terminal_kinds = {e["eventKind"] for e in events if e["eventKind"] in ("accepted", "rejected", "timeout")}
        if kind != "present" and len(terminal_kinds) > 1:
            status = "conflict"
        elif len(wanted) > 1:
            status = "ambiguous"
        elif not wanted:
            if kind == "accept" and any(e["eventKind"] == "rejected" for e in events):
                status = "mismatch"
            elif kind == "accept" and any(e["eventKind"] == "timeout" for e in events):
                status = "timeout"
            else:
                status = "unknown" if manifest.get("windowClosed") is True else "pending"
        else:
            event = wanted[0]
            if event["eventRef"] in consumed:
                status = "ambiguous"
            elif any(e["eventKind"] in ("rejected", "timeout") for e in events) and kind == "accept":
                status = "conflict"
            elif kind in ("present", "accept"):
                cell = {k: v for k, v in p.items() if k != "dependsOn"}
                checked = evaluate(dict(current=True, windowClosed=True, plan=[cell],
                                        observations=[dict(event, outcome=event["eventKind"])]))
                status = checked["status"]
            else:
                status = ("unknown" if "value" in p and not _is_int(event.get("value")) else
                          "mismatch" if "value" in p and p["value"] != event["value"] else "matched")
            if status == "matched":
                consumed.add(event["eventRef"])
                mappings[p["id"]] = event
        diagnostics.append(dict(stepRef=p["id"], kind=kind, status=status,
                                eventRefs=[e["eventRef"] for e in wanted]))

    step_status = {d["stepRef"]: d["status"] for d in diagnostics}
    steps = {p["id"]: p for p in plan}
    for p in plan:
        deps = p.get("dependsOn", [])
        if not isinstance(deps, list) or any(not isinstance(ref, str) for ref in deps):
            return result("error", "invalid_dependencies", diagnostics)
        for ref in deps:
            a, b = mappings.get(ref), mappings.get(p["id"])
            if not a or not b or a["domain"] != b["domain"]:
                status = ("pending" if "pending" in (step_status.get(ref), step_status.get(p["id"]))
                          else "unknown")
            elif steps[ref].get("kind", "present") == "present" and p.get("kind") == "accept":
                if not a.get("transactionRef") or not b.get("transactionRef"):
                    status = "unknown"
                elif a["transactionRef"] != b["transactionRef"]:
                    status = "mismatch"
                else:
                    status = ("matched" if (a["edge"], PHASES[a["phase"]]) <
                              (b["edge"], PHASES[b["phase"]]) else "mismatch")
            else:
                status = ("matched" if (a["edge"], PHASES[a["phase"]]) <
                          (b["edge"], PHASES[b["phase"]]) else "mismatch")
            diagnostics.append(dict(stepRef=p["id"], dependencyRef=ref, kind="dependency", status=status))
    priority = ("conflict", "mismatch", "ambiguous", "timeout", "unknown", "pending")
    status = next((s for s in priority if any(d["status"] == s for d in diagnostics)), "matched")
    return result(status, "fixed_coordinate_event_comparison", diagnostics)
