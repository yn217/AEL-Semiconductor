"""Instance-scoped orchestration for the §9.2 coherency judge.

The same line name can occur in multiple instances. Never compare their
permissions or operations as though they were a single physical line.
"""
from . import coherency_contract


def _scope_error(model, record):
    for key in ("snapshotId", "profileId"):
        if not model.get(key) or record.get(key) != model[key]:
            return "snapshot_or_profile_unknown_or_different"
    instance = record.get("instancePath")
    if not isinstance(instance, str) or not instance or instance == "unknown":
        return "instance_scope_unknown"
    if model.get("instancePath") and instance != model["instancePath"]:
        return "instance_scope_different"
    return None


def analyze_scoped(model, line_states=(), operations=(), litmus=None, outcomes=()):
    """Run the existing judge independently per instance, preserving exclusions.

    The model must identify the snapshot and profile. Records without matching
    scope are reported as unknown. Litmus is judged separately from line data.
    """
    groups, unknown = {}, []
    for kind, records in (("lineStates", line_states), ("operations", operations)):
        for record in records:
            reason = _scope_error(model, record)
            if reason:
                unknown.append(dict(kind=kind, recordId=record.get("id"), status="unknown", reason=reason))
                continue
            group = groups.setdefault(record["instancePath"], dict(lineStates=[], operations=[]))
            group[kind].append(record)

    instances = []
    for path, group in sorted(groups.items()):
        result = coherency_contract.analyze(model, group["lineStates"], group["operations"])
        instances.append(dict(instancePath=path, lineCoherence=result["lineCoherence"]))

    if litmus is None:
        ordering = dict(status="unknown", barriers=[], outcomes=[], reason="litmus_not_supplied")
    else:
        reason = _scope_error(model, litmus)
        if reason:
            ordering = dict(status="unknown", barriers=[], outcomes=[], reason=reason)
        else:
            ordering = coherency_contract.analyze(model, litmus=litmus, outcomes=outcomes)["memoryOrdering"]
    return dict(instances=instances, unknownRecords=unknown, memoryOrdering=ordering,
                modelFindings=coherency_contract.check_model(model), behaviorVerified=False)
