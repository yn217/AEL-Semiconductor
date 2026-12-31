"""Read-only projection for the existing EDA comparison endpoint."""
from collections import OrderedDict
from threading import Lock

from sael.core import eda_report, eda_capability

_cache_lock = Lock()



def workbench_page(model, requirement=None, offset=0):
    page = eda_report.page(model, requirement, offset)
    # A model is bound to one snapshot and profile. Pagination changes the
    # report rows, while the adapter summary covers the entire selected scope.
    with _cache_lock:
        cache = getattr(model, "_eda_workbench_summaries", None)
        if cache is None:
            cache = model._eda_workbench_summaries = OrderedDict()
        if requirement in cache:
            cache.move_to_end(requirement)
            page["adapterView"] = cache[requirement]
            return page
    view = _adapter_view(model, requirement)
    with _cache_lock:
        cache[requirement] = view
        cache.move_to_end(requirement)
        while len(cache) > 8:
            cache.popitem(last=False)
    page["adapterView"] = view
    return page


def _adapter_view(model, requirement):
    requirements = ([model.records[requirement]] if requirement in model.records
                    and model.records[requirement].get("kind") == "Requirement"
                    else [] if requirement else model.by_kind["Requirement"])
    constraints = [(req["id"], c) for req in requirements for c in req.get("edaConstraints", [])
                   if model.profile in c["profiles"]]
    by_metric = {}
    for i, (req_id, constraint) in enumerate(constraints):
        by_metric.setdefault((req_id, constraint["metric"]), []).append((i, constraint))
    requested = {c["metric"] for _, c in constraints}
    satisfied, runs = set(), []
    run_count = 0
    details = []
    for run in model.by_kind["EvidenceRun"]:
        if run["profileId"] != model.profile:
            continue
        state = getattr(model, "runs", {}).get(run["id"], "unknown")
        tool = run.get("tool") or {}
        metrics, scopes, formats = set(), set(), {}
        has_measurements = False
        for measurement in run.get("edaMeasurements", []):
            if requirement and measurement["requirementId"] != requirement:
                continue
            has_measurements = True
            format_id = ("sta-fixed-slack" if eda_report.is_sta_text_measurement_id(measurement.get("id"))
                         else "ael-eda-csv")
            if format_id not in formats:
                formats[format_id] = eda_capability.classify(tool.get("name"), tool.get("version"), format_id, "1")
            capability = formats[format_id]
            if measurement.get("scope"):
                scopes.add(measurement["scope"])
            req_id = measurement.get("requirementId")
            for i, constraint in by_metric.get((req_id, measurement.get("metric")), ()):
                try:
                    comparison = eda_report.compare(constraint, measurement)
                except (ValueError, KeyError):
                    comparison = dict(status="unknown", reasons=["invalid measurement or constraint"])
                current = (state == "current" and measurement.get("method") == "measured"
                           and capability["status"] == "supported")
                if current and comparison["status"] in ("pass", "fail"):
                    satisfied.add(i)
                    metrics.add(measurement["metric"])
                if len(details) < 100:
                    details.append(dict(runId=run["runId"], requirementId=req_id, metric=measurement["metric"],
                                        scope=measurement.get("scope"), corner=measurement.get("corner"),
                                        original=dict(value=measurement.get("value"), unit=measurement.get("unit")),
                                        normalizedValue=comparison.get("value"), normalizedUnit=comparison.get("unit"),
                                        comparisonStatus=comparison["status"] if current else "informational",
                                        thresholdComparison=comparison["status"], evidenceAccepted=False,
                                        capability=capability["status"],
                                        artifactId=measurement.get("artifactId"), sourceLine=measurement.get("sourceLine")))
        if requirement and not has_measurements:
            continue
        run_count += 1
        if len(runs) < 100:
            capability = (next(iter(formats.values())) if len(formats) == 1 else
                          dict(status="mixed", formats=sorted(formats)) if formats else
                          eda_capability.classify(tool.get("name"), tool.get("version"), "ael-eda-csv", "1"))
            runs.append(dict(runId=run["runId"], tool={k: tool.get(k) for k in ("name", "version")},
                             state=state, scopes=sorted(scopes), acquiredMetrics=sorted(metrics), capability=capability))
    missing = {c["metric"] for i, (_, c) in enumerate(constraints) if i not in satisfied}
    return dict(readOnly=True, externalExecution="separate_approval",
                               requirementStatus="unknown", requestedMetrics=sorted(requested),
                               acquiredMetrics=sorted(requested - missing),
                               missingMetrics=sorted(missing), evidence=details, runs=runs,
                               omittedRuns=max(0, run_count - 100))
