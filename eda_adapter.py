"""Read-only EDA adapter boundary: capability declaration, runner gate, per-requirement tool-evidence view."""
import eda_report

CAPABILITY = dict(adapterId="eda-evidence-run", adapterVersion="0.1", toolName="registered-report",
                  readOnly=True, artifactKinds=["log", "other"], formatVersions=["csv-v1", "sarif-2.1.0"],
                  limitations=["Does not execute external tools", "Tool PASS is not requirement PASS"])
FORBIDDEN_KEYS = ("shell", "command", "env", "environment", "license", "licenseInfo")


def authorize_execution(request, approvals=()):
    """External execution is a separate feature; refuse anything not explicitly approved."""
    if not isinstance(request, dict) or not request.get("runnerId") or request["runnerId"] not in approvals:
        raise PermissionError("External execution requires an explicitly approved runner")
    bad = [key for key in FORBIDDEN_KEYS if key in request]
    if bad:
        raise PermissionError("Forbidden request fields: " + ",".join(bad))
    return request["runnerId"]


def summary(model, requirement):
    """Tool/version, scope, acquired vs missing metrics, raw and normalized values, diagnostics.

    toolStatus mirrors tool results only; requirementStatus is never derived from it.
    """
    req = model.records.get(requirement)
    if not req or req["kind"] != "Requirement":
        raise ValueError("Unknown requirement")
    declared = [c for c in req.get("edaConstraints", []) if model.profile in c["profiles"]]
    rows = list(eda_report.rows(model, requirement))
    metrics, acquired = [], set()
    for row in rows:
        if row["status"] == "missing":
            continue
        acquired.add(row["constraint"]["metric"])
        run = next((r for r in model.by_kind["EvidenceRun"] if r["runId"] == row["runId"]
                    and r["profileId"] == model.profile), {})
        m = row["measurement"]
        metrics.append(dict(metric=m["metric"], tool=run.get("tool"), scope=m["scope"], corner=m["corner"],
                            original=dict(value=m["value"], unit=m["unit"]), normalized=row.get("value"),
                            normalizedUnit=row.get("unit"), toolStatus=row["status"], runState=row["runState"],
                            sourceLine=m.get("sourceLine"), artifactId=m.get("artifactId")))
    names = [c["metric"] for c in declared]
    return dict(requirementId=requirement, capability=CAPABILITY, metrics=metrics,
                acquiredMetrics=sorted(set(names) & acquired),
                missingMetrics=sorted(set(names) - acquired),
                diagnostics=eda_report.diagnostic_page(model)["items"],
                requirementStatus="unknown")
