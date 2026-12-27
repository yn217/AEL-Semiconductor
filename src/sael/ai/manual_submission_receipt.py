"""Read the outcome of a manual requirement submission without exposing its contents."""
import re


def read(model, target, request_id):
    if (not isinstance(target, str) or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,159}", target)
            or not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", request_id)):
        raise ValueError("Invalid submission receipt query")
    record = model.records.get(target)
    if record is None:
        return dict(state="not-found")
    receipt = record.get("extensions", {}).get("manualDraft", {})
    profiles = record.get("applicability", {}).get("profiles", ())
    if (record.get("kind") != "Requirement" or model.profile not in profiles
            or not isinstance(receipt, dict) or receipt.get("requestId") != request_id):
        return dict(state="conflict")
    return dict(state="committed", baseSnapshotId=receipt.get("snapshotId"))
