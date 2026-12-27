"""Read-only §8.3 projection of frontend instance and port width evidence."""
from copy import deepcopy

from .elaborated_design import from_result


def preview_instances(result, *, snapshot_id, profile_id, top=None):
    """Use only the supplied frontend result, bound to the requested scope."""
    if not isinstance(result, dict) or not snapshot_id or not profile_id:
        return {"status": "unknown", "instances": [], "diagnostics": ["SCOPE_UNDEFINED"]}
    if result.get("snapshotId") != snapshot_id or result.get("profileId") != profile_id:
        return {"status": "stale", "instances": [], "diagnostics": ["SCOPE_MISMATCH"]}
    if result.get("status") not in ("elaborated", "partial"):
        return {"status": "unknown", "instances": [], "diagnostics": ["FRONTEND_NOT_READY"]}
    normalized = from_result(deepcopy(result), top)
    for instance in normalized["instances"]:
        for port in instance.get("ports") or []:
            width = port.get("width")
            expression = width.get("expression") if isinstance(width, dict) else None
            resolved = width.get("resolved") if isinstance(width, dict) else None
            if not (type(resolved) is int and resolved > 0 and isinstance(expression, str)
                    and expression.strip()):
                port["width"] = {"resolved": None, "expression": expression}
                normalized["diagnostics"].append({"code": "width-unresolved",
                    "where": instance["instanceId"], "port": port.get("name")})
    return dict(normalized, status=result["status"], snapshotId=snapshot_id, profileId=profile_id)
