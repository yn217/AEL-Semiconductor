"""docs/52 9.4: Core-side view model for line state table, agent timeline and litmus results."""
import json

import coherency_contract


def _unknown(reason, **extra):
    return dict(status="unknown", reason=reason, **extra)


def _stale(rec, snapshot, profile):
    return rec.get("snapshotId") != snapshot or rec.get("profileId") != profile


def _field(rec, key):
    return rec[key] if key in rec and rec[key] is not None else "unknown"


def _provenance(rec):
    return dict(sourceAnchorRefs=_field(rec, "sourceAnchorRefs"), instancePath=_field(rec, "instancePath"),
                recordClass=_field(rec, "recordClass"), approvalState=_field(rec, "approvalState"))


def line_state_table(line_states, snapshot, profile):
    """Rows per (line, agent); different lines are never merged, absent fields are 'unknown' (not 0/false)."""
    lines = {}
    for rec in line_states or []:
        line, agent = rec.get("lineRef"), rec.get("agentRef")
        if not line or not agent:
            lines.setdefault(line or "unknown", []).append(_unknown("ref_missing", recordId=rec.get("id")))
            continue
        base = dict(recordId=rec.get("id"), agentRef=agent, **_provenance(rec))
        if _stale(rec, snapshot, profile):
            row = dict(base, **_unknown("stale_snapshot_or_profile"))
        else:
            row = dict(base, status="observed", state=_field(rec, "stateRef"), owner=_field(rec, "owner"),
                       sharers=_field(rec, "sharers"), dirty=_field(rec, "dirty"),
                       transientRefs=_field(rec, "transientRefs"))
        lines.setdefault(line, []).append(row)
    return [dict(lineRef=k, rows=v) for k, v in sorted(lines.items())]


def agent_timeline(operations, snapshot, profile):
    """Per-agent operation order by numeric 'time'; operations without time are listed apart, never placed by guess."""
    agents = {}
    for op in operations or []:
        agent = op.get("requesterRef") or "unknown"
        slot = agents.setdefault(agent, dict(agentRef=agent, ordered=[], unordered=[]))
        entry = dict(recordId=op.get("id"), kind=op.get("kind"), lineRef=op.get("lineRef"),
                     phase=_field(op, "phase"), **_provenance(op))
        if _stale(op, snapshot, profile):
            slot["unordered"].append(dict(entry, **_unknown("stale_snapshot_or_profile")))
            continue
        t = op.get("time")
        if isinstance(t, bool) or not isinstance(t, (int, float)):
            slot["unordered"].append(dict(entry, **_unknown("time_missing")))
        else:
            slot["ordered"].append(dict(entry, status="observed", time=t))
    for slot in agents.values():
        slot["ordered"].sort(key=lambda e: e["time"])
    return [agents[k] for k in sorted(agents)]


def _key(outcome):
    return json.dumps(outcome, sort_keys=True)


def litmus_results(litmus, observed, snapshot, profile):
    """Classify observed outcomes against the spec's allowed/forbidden sets; unlisted outcomes stay unknown."""
    if _stale(litmus, snapshot, profile):
        return [_unknown("stale_snapshot_or_profile", litmusId=litmus.get("id"))]
    allowed_values = litmus.get("allowedOutcomes", [])
    forbidden_values = litmus.get("forbiddenOutcomes", [])
    allowed = {_key(o) for o in allowed_values} if isinstance(allowed_values, list) else set()
    forbidden = {_key(o) for o in forbidden_values} if isinstance(forbidden_values, list) else set()
    if not allowed and not forbidden:
        return [_unknown("expectation_undefined", litmusId=litmus.get("id"))]
    rows = []
    for obs in observed or []:
        base = dict(litmusId=litmus.get("id"), observationId=obs.get("id"), outcome=obs.get("outcome"),
                    **_provenance(obs))
        if _stale(obs, snapshot, profile):
            rows.append(dict(base, **_unknown("stale_snapshot_or_profile")))
            continue
        k = _key(obs.get("outcome"))
        verdict = coherency_contract.judge_outcome(
            dict(allowedOutcomes=sorted(allowed) if isinstance(allowed_values, list) else "unknown",
                 forbiddenOutcomes=sorted(forbidden) if isinstance(forbidden_values, list) else "unknown"), k)
        if verdict["status"] == coherency_contract.PASS and any(
                coherency_contract.check_barrier(b) for b in litmus.get("barriers", [])):
            rows.append(dict(base, **_unknown("barrier_observation_incomplete")))
        elif verdict["status"] == coherency_contract.UNDEFINED:
            rows.append(dict(base, **_unknown("spec_conflict")))
        elif verdict["status"] == coherency_contract.VIOLATION:
            rows.append(dict(base, status="fail", reason="forbidden_outcome_observed"))
        elif verdict["status"] == coherency_contract.PASS:
            rows.append(dict(base, status="pass", reason="allowed_outcome"))
        else:
            rows.append(dict(base, **_unknown("outcome_not_listed")))
    if not rows:
        rows.append(_unknown("not_observed", litmusId=litmus.get("id")))
    return rows


KINDS = ("CoherenceModel", "LineState", "CoherenceOperation", "Litmus", "LitmusObservation")


def _analysis(model, line_states, operations, snapshot, profile):
    if model is None:
        return dict(status="unknown", reason="model not stated")
    if ("snapshotId" in model or "profileId" in model) and _stale(model, snapshot, profile):
        return dict(status="unknown", reason="stale_snapshot_or_profile")
    if any(_stale(r, snapshot, profile) for r in line_states + operations):
        return dict(status="unknown", reason="stale_snapshot_or_profile")
    return coherency_contract.analyze(model, line_states, operations)


def read_view(snapshot_id, profile_id, records, model=None):
    """Snapshot-pinned read view (CANDIDATE, not a formal type). Records of other snapshot/profile stay unknown rows."""
    records = [r for r in records or [] if isinstance(r, dict) and r.get("kind") in KINDS]
    if not records:
        return dict(snapshotId=snapshot_id, profileId=profile_id, status="unknown",
                    reason="coherency records are not stated", lines=[], timeline=[], litmus=[],
                    analysis=dict(status="unknown", reason="coherency records are not stated"))
    of = lambda kind: [r for r in records if r["kind"] == kind]
    if model is None:
        current_models = [r for r in of("CoherenceModel") if not _stale(r, snapshot_id, profile_id)]
        if len(current_models) == 1:
            model = current_models[0]
        elif len(current_models) > 1:
            model = None  # No model reference selects one of the competing declarations.
    litmus = []
    for lit in of("Litmus"):
        mine = [o for o in of("LitmusObservation") if o.get("litmusRef") == lit.get("id")]
        litmus.append(dict(litmusId=lit.get("id"), **_provenance(lit),
                           allowedOutcomes=_field(lit, "allowedOutcomes"),
                           forbiddenOutcomes=_field(lit, "forbiddenOutcomes"),
                           results=litmus_results(lit, mine, snapshot_id, profile_id)))
    operations = [dict(r, kind=r.get("operationKind", r.get("operationKindRef"))) for r in of("CoherenceOperation")]
    return dict(snapshotId=snapshot_id, profileId=profile_id, status="ok", reason=None,
                lines=line_state_table(of("LineState"), snapshot_id, profile_id),
                timeline=agent_timeline(operations, snapshot_id, profile_id), litmus=litmus,
                analysis=_analysis(model, of("LineState"), operations, snapshot_id, profile_id))
