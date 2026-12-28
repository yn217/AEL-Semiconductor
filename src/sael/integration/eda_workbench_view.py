"""Read-only projection for the existing EDA comparison endpoint."""
from sael.core import eda_report


def workbench_page(model, requirement=None, offset=0):
    page = eda_report.page(model, requirement, offset)
    requirements = ([model.records[requirement]] if requirement in model.records
                    and model.records[requirement].get("kind") == "Requirement"
                    else [] if requirement else model.by_kind["Requirement"])
    requested = {c["metric"] for req in requirements for c in req.get("edaConstraints", [])
                 if model.profile in c["profiles"]}
    acquired, runs = set(), []
    for run in model.by_kind["EvidenceRun"]:
        if run["profileId"] != model.profile:
            continue
        measurements = [m for m in run.get("edaMeasurements", [])
                        if not requirement or m["requirementId"] == requirement]
        if requirement and not measurements:
            continue
        state = getattr(model, "runs", {}).get(run["id"], "unknown")
        metrics = sorted({m["metric"] for m in measurements if m["method"] == "measured" and state == "current"})
        acquired.update(metrics)
        tool = run.get("tool") or {}
        runs.append(dict(runId=run["runId"], tool={k: tool.get(k) for k in ("name", "version")},
                         state=state, scopes=sorted({m["scope"] for m in measurements if m.get("scope")}),
                         acquiredMetrics=metrics))
    page["adapterView"] = dict(readOnly=True, externalExecution="separate_approval",
                               requirementStatus="unknown", requestedMetrics=sorted(requested),
                               acquiredMetrics=sorted(requested & acquired),
                               missingMetrics=sorted(requested - acquired), runs=runs[:100],
                               omittedRuns=max(0, len(runs) - 100))
    return page
