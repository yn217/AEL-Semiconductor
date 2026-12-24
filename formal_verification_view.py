"""docs/60 9.3: snapshot-pinned read payload for the formal counterexample GUI.

The formal report registration contract is pending (docs/60 section 8), so the Core route passes no report and
the GUI shows unknown. A report of another snapshot/profile is rejected, never mixed in.
"""
import formal_report


def read_view(snapshot_id, profile_id, report=None):
    base = dict(snapshotId=snapshot_id, profileId=profile_id)
    if report is None:
        return dict(base, status="unknown", reason="report_not_registered", report=None)
    if not isinstance(report, dict) or report.get("kind") != formal_report.KIND:
        return dict(base, status="rejected", reason="invalid_report", report=None)
    for key, expected in (("snapshotId", snapshot_id), ("profileId", profile_id)):
        if report.get(key) != expected:
            return dict(base, status="rejected", reason=f"{key[:-2]}_mismatch", report=None)
    try:
        normalized = formal_report.normalize_report(report, snapshot_id, profile_id)
    except ValueError:
        return dict(base, status="rejected", reason="invalid_report", report=None)
    return dict(base, status="ok", reason=None, report=normalized)
