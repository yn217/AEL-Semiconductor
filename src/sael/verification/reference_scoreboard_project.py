"""Read a manually registered reference-model/scoreboard candidate without executing it."""
import json
from pathlib import Path

from sael.verification import reference_scoreboard as scoreboard

SOURCE = "analysis/reference-scoreboard.json"


def project_view(project, snapshot_id, profile_id):
    from sael.source.model_loader import safe_path
    from sael.source.preview_file import read_preview
    path = safe_path(Path(project), SOURCE)
    if not path.is_file():
        return dict(scoreboard.view({}, [], [], None, snapshot_id, profile_id),
                    registration=dict(status="unknown", reason="not_registered"))
    try:
        raw, digest = read_preview(path)
        data = json.loads(raw)
        if data.get("kind") != "reference-scoreboard-candidate":
            raise ValueError("invalid kind")
        model = data["model"]
        if not isinstance(model, dict) or not model.get("versionDigest"):
            raise ValueError("model version required")
        if (model.get("snapshotId"), model.get("profileId")) != (snapshot_id, profile_id):
            raise ValueError("model scope mismatch")
        evidence = data.get("evidence", [])
        if not isinstance(evidence, list) or not all(isinstance(e, dict) for e in evidence):
            raise ValueError("invalid evidence")
        # A manually supplied status alone is insufficient to establish execution.
        normalized = []
        for entry in evidence:
            e = dict(entry)
            if str(e.get("provenance") or "").lower() not in ("tool", "simulation", "actual"):
                e["demo"] = True
            normalized.append(e)
        events = model.get("events")
        unverified = isinstance(events, list) and any(not isinstance(e, dict) or
                e.get("modelVersionDigest") != model["versionDigest"] for e in events)
        current = dict(model, events=None) if unverified else model
        result = scoreboard.view(current, data.get("rtlDigests", []), normalized, None, snapshot_id, profile_id)
        if unverified:
            result["matching"] = dict(status="unknown", reason="event_model_version_unverified",
                                      results=[], pending=[])
        result["matching"]["executionEvidence"] = False
        return dict(result, registration=dict(status="ok", source=SOURCE, sourceDigest=digest))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return dict(scoreboard.view({}, [], [], None, snapshot_id, profile_id),
                    registration=dict(status="rejected", reason="invalid_or_foreign_registration"))
