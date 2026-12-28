"""docs/60 9.3: snapshot-pinned read payload for the formal counterexample GUI.

The formal report registration contract is pending (docs/60 section 8), so the Core route passes no report and
the GUI shows unknown. A report of another snapshot/profile is rejected, never mixed in.
"""
import json
from pathlib import Path

import formal_report
from sael.source.model_loader import safe_path


def project_view(project, snapshot_id, profile_id):
    """Load an optional already-written candidate report. Never runs a solver."""
    path = safe_path(Path(project), "analysis/formal-report.json")
    if not path.is_file():
        return read_view(snapshot_id, profile_id)
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("report too large")
        report = json.loads(path.read_text(encoding="utf-8"))
        return read_view(snapshot_id, profile_id, report)
    except (OSError, ValueError, TypeError, AttributeError):
        return dict(snapshotId=snapshot_id, profileId=profile_id, status="rejected", reason="invalid_report", report=None)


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
