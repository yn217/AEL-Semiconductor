"""Validation of GapRecord / GapAction / GapApprovalEntry against schemas/gap-record.schema.json.

Pure checks. Nothing here approves, persists or edits a record; approval is
done by gap_approval, history storage by gap_journal.
"""
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from gap_review import GapState

SCHEMA = Path(__file__).resolve().parent / "contracts/schemas/gap-record.schema.json"
STATUS = {"draft": "draft", "reviewed": "reviewed", "approved": "approved", "deprecated": "expired"}


@lru_cache(maxsize=1)
def _validators():
    schema = json.loads(SCHEMA.read_text("utf8"))
    return {kind: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for kind, name in (("GapRecord", "gap"), ("GapAction", "gapAction"),
                               ("GapApprovalEntry", "gapApprovalEntry"))}


def approval_entry_issues(entry):
    if not isinstance(entry, dict) or not _validators()["GapApprovalEntry"].is_valid(entry):
        return ["invalid_schema"]
    return []


def status(record):
    """Distinct draft / reviewed / approved / expired state from record lifecycle."""
    return STATUS[record["lifecycle"]]


def _basis_issues(model, record, kind):
    if not isinstance(record, dict) or record.get("kind") != kind or not _validators()[kind].is_valid(record):
        return ["invalid_schema"]
    if record["profileId"] != model.profile or record["baseSnapshotId"] != model.snapshot_id:
        return ["snapshot_or_profile"]
    if any(a not in model.resolved or model.records.get(a, {}).get("kind") != "Anchor"
           for a in record["sourceAnchorRefs"]):
        return ["unresolved_anchor"]
    return []


def gap_record_issues(model, record, other_ids=()):
    issues = _basis_issues(model, record, "GapRecord")
    if not issues and record["id"] in other_ids:
        issues.append("duplicate_id")
    return issues


def gap_state(model, record, digest):
    """Initial candidate state for a valid, non-expired record; None otherwise."""
    if gap_record_issues(model, record) or status(record) == "expired":
        return None
    scope = record["searchScope"]
    targets = tuple(sorted(json.dumps(t, sort_keys=True, separators=(",", ":")) for t in record["targets"]))
    return GapState(record["id"], record["revision"], digest, record["profileId"], targets,
                    tuple(scope["inspectedUnitRefs"]), tuple(scope["missingUnitRefs"]))


def gap_action_issues(model, action, record, digest):
    """Check an action's schema and exact gap version binding. Authority is not checked here."""
    issues = _basis_issues(model, action, "GapAction")
    if issues:
        return issues
    if gap_record_issues(model, record):
        return ["invalid_gap_record"]
    if status(record) == "expired":
        return ["gap_expired"]
    if (action["gapRef"], action["gapRevision"], action["gapDigest"]) != (record["id"], record["revision"], digest):
        issues.append("gap_version_mismatch")
    if action["profileId"] != record["profileId"]:
        issues.append("snapshot_or_profile")
    return issues


def operation_ref(records, ref):
    """Resolve an Operation reference. A GapRecord is never an Operation."""
    record = records.get(ref)
    if record is None:
        raise ValueError("unresolved_operation")
    if record.get("kind") == "GapRecord":
        raise ValueError("gap_record_is_not_operation")
    if record.get("kind") != "OperationDefinition":
        raise ValueError("unresolved_operation")
    return record
