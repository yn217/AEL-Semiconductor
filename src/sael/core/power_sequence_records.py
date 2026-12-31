"""Connect §9.1 power transitions to the existing §9.2 ordering analysis."""
import hashlib
import json

from . import power_contract
from .power_scoped_catalog import power_catalog


def transition_digest(record):
    """Digest the exact candidate reviewed for adoption."""
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def analyze_power_transition(records, transition_id, *, snapshot, profile, anchor_ids, instance_ids,
                             adoption, role_bindings, in_flight=(), upf=(), measured=()):
    """Analyze only explicitly adopted order edges and sourced step roles.

    adoption is a current approved transition review. role_bindings maps step
    IDs to {role, snapshotId, profileId, sourceAnchorRefs}. No order is inferred
    from action text. UPF and measured evidence remain separate.
    """
    def unknown(reason, findings=()):
        return dict(status="unknown", reason=reason, findings=list(findings), approved=False)

    catalog = power_catalog(records, snapshot=snapshot, profile=profile, anchor_ids=anchor_ids,
                            instance_ids=instance_ids, layer="spec_intent")
    if catalog["findings"]:
        status = "conflict" if any(f["code"] == "STEP_CYCLE" for f in catalog["findings"]) else "unknown"
        return dict(unknown("candidate graph is invalid", catalog["findings"]), status=status)
    transition = catalog["records"].get(transition_id)
    if not transition or transition["kind"] != "PowerTransition":
        return unknown("transition is unresolved")
    anchors = set(anchor_ids)
    def current(item):
        return (isinstance(item, dict) and (item.get("snapshotId"), item.get("profileId")) == (snapshot, profile)
                and isinstance(item.get("sourceAnchorRefs"), list) and bool(item["sourceAnchorRefs"])
                and all(isinstance(a, str) and a in anchors for a in item["sourceAnchorRefs"]))
    if (not current(adoption) or adoption.get("decision") != "approved" or adoption.get("transitionRef") != transition_id
            or adoption.get("recordDigest") != transition_digest(transition)):
        return unknown("transition adoption is unresolved")
    if not isinstance(role_bindings, dict):
        return unknown("role bindings are unresolved")
    events, order, missing, missing_order = [], [], [], []
    steps = transition["steps"]
    for step in steps:
        sid = step["stepId"]
        binding = role_bindings.get(sid)
        if (not current(binding) or binding.get("role") not in power_contract.ROLES
                or step["action"]["status"] != "specified"):
            missing.append(sid)
            continue
        events.append(dict(id=sid, role=binding["role"]))
    event_ids = {e["id"] for e in events}
    for step in steps:
        predecessors = step["after"]
        if not isinstance(predecessors, list):
            if predecessors.get("status") == "unknown":
                missing_order.append(step["stepId"])
            continue
        for before in predecessors:
            if before in event_ids and step["stepId"] in event_ids:
                order.append(dict(before=before, after=step["stepId"]))
    in_flight = list(in_flight)
    flights = [dict(id=f.get("id"), expect=f.get("expect")) for f in in_flight if current(f) and f.get("id")]
    evidence = {"upf": list(upf), "measured": list(measured)}
    result = power_contract.analyze(dict(events=events, order=order, inFlight=flights, evidence=evidence,
                                        snapshot=snapshot, profile=profile))
    if missing or missing_order or len(flights) != len(in_flight):
        if result["status"] != "conflict":
            result["status"] = "unknown"
    return dict(result, unresolvedSteps=missing, unresolvedOrder=missing_order,
                uncheckedReferences=catalog["unchecked"], approved=False)
