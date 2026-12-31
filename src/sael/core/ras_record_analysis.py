"""Analyze §9.1 RAS candidates using explicit, scoped injection context."""
from . import ras_contract
from .ras_scoped_catalog import ras_catalog


def analyze_ras_records(records, protection_id, injection_id, *, snapshot, profile, anchor_ids,
                        references, context=None, expectations=None, observed=None):
    """Join candidate records with separately sourced §9.2 inputs.

    Injection point, layout and aspect expectations are not inferred from the
    candidate type. Context and expectations must carry their own source scope.
    Observation scope is checked by the existing Core evaluator.
    """
    def unknown(reason, findings=()):
        return dict(verdict="unknown", reason=reason, findings=list(findings), approved=False)

    catalog = ras_catalog(records, snapshot=snapshot, profile=profile, anchor_ids=anchor_ids, references=references)
    if catalog["findings"] or catalog["unchecked"] or catalog["status"] != "candidate":
        return unknown("candidate references are unresolved", catalog["findings"])
    by_id = catalog["records"]
    protection, injection = by_id.get(protection_id), by_id.get(injection_id)
    if (not protection or protection["kind"] != "Protection" or not injection
            or injection["kind"] != "FaultInjection" or injection["targetRef"] != protection_id):
        return unknown("protection or injection reference is unresolved")
    anchors = set(anchor_ids)
    def current(value):
        return (isinstance(value, dict) and (value.get("snapshotId"), value.get("profileId")) == (snapshot, profile)
                and value.get("instancePath") == protection["instancePath"]
                and isinstance(value.get("sourceAnchorRefs"), list) and bool(value["sourceAnchorRefs"])
                and all(isinstance(a, str) and a in anchors for a in value["sourceAnchorRefs"]))
    if not current(context) or context.get("point") not in ras_contract.POINTS:
        return unknown("injection point is not sourced for this scope")
    if expectations is not None and not current(expectations):
        return unknown("expectations are not sourced for this scope")
    if expectations is not None and not isinstance(expectations.get("aspects"), dict):
        return unknown("expectation aspects are missing")
    if observed is not None and not isinstance(observed, dict):
        return unknown("observation is not an object")
    if observed is not None and not current(observed):
        observed = {}  # an unscoped observation cannot establish a match
    layout = None
    supplied_layout = context.get("layout")
    if (isinstance(supplied_layout, dict) and current(supplied_layout)
            and supplied_layout.get("id") == protection.get("layoutRef")
            and isinstance(supplied_layout.get("bits"), list)):
        layout = supplied_layout.get("bits")
    inj = dict(injection, point=context["point"])
    classes = [r for r in by_id.values() if r["kind"] == "ErrorClass" and r["instancePath"] == protection["instancePath"]]
    result = ras_contract.evaluate_case(protection, inj, classes,
        expectations=(expectations or {}).get("aspects", {}), observed=observed,
        observe_point=(observed or {}).get("point"), layout=layout, snapshot=snapshot, profile=profile)
    if result["verdict"] == "pass" and any(f["code"] == "CLASSIFICATION_UNKNOWN" for f in result["findings"]):
        result["verdict"] = "unknown"
    return dict(result, approved=False)
