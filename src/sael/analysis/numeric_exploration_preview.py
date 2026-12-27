"""Read-only §8.3 registration and obligation mapping for one scoped numeric spec."""
from sael.analysis.datapath_numeric_exploration import numeric_candidates, coverage_summary
from sael.combination.interaction_cases import register_numeric_candidates
from sael.combination.decision_table import numeric_candidate_rows
from sael.verification.coverage_report import map_numeric_candidates


def preview_numeric(spec, model, *, snapshot_id, profile_id, version, table_id, row_budget=100):
    """Register candidates for the supplied snapshot. The budget limits displayed rows."""
    if type(row_budget) is not int or row_budget < 1:
        return dict(status="error", reason="INVALID_BUDGET")
    if not snapshot_id or not profile_id or not version or not table_id:
        return dict(status="unknown", reason="SCOPE_UNDEFINED")
    if (not isinstance(spec, dict) or spec.get("snapshotId") != snapshot_id
            or spec.get("version") != version or getattr(model, "snapshot_id", None) != snapshot_id
            or getattr(model, "profile", None) != profile_id):
        return dict(status="stale", reason="SCOPE_MISMATCH")
    candidates = numeric_candidates(spec, profile_id)
    registration = register_numeric_candidates(candidates, profile_id, version)
    registered = registration["registered"]
    rows, row_refs = numeric_candidate_rows(table_id, profile_id, registered)
    mapping = map_numeric_candidates(model, registered)
    rows.sort(key=lambda r: r["id"])
    remaining = rows[row_budget:]
    return dict(status="partial" if remaining or registration["rejected"] else "candidate",
                snapshotId=snapshot_id, profileId=profile_id, specVersion=version,
                candidates=candidates, registration=registration, mapping=mapping,
                rows=rows[:row_budget], rowRefs=row_refs,
                pendingRowIds=[r["id"] for r in remaining],
                summary=coverage_summary(candidates), behaviorVerified=False)
