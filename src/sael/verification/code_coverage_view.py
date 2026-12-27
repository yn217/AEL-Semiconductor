"""docs/58 9.4: snapshot-pinned read payload for the code coverage GUI.

The report registration contract is pending (docs/58 section 8), so the Core route passes no report and the
GUI shows unknown. A supplied report of another snapshot/profile is rejected, never mixed in.
"""


def read_view(snapshot_id, profile_id, line_counts, report=None):
    base = dict(snapshotId=snapshot_id, profileId=profile_id, lineCounts=dict(line_counts or {}))
    if report is None:
        return dict(base, status="unknown", reason="report_not_registered", report=None)
    if not isinstance(report, dict) or not report.get("runId"):
        return dict(base, status="rejected", reason="invalid_report", report=None)
    for key, expected in (("snapshot", snapshot_id), ("profile", profile_id)):
        if report.get(key) != expected:
            return dict(base, status="rejected", reason=f"{key}_mismatch", report=None)
    return dict(base, status="ok", reason=None, report=report)
