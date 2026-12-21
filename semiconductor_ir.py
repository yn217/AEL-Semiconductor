"""Candidate checks for the docs/89 8.2 common IR record (not the formal schema)."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads((Path(__file__).parent / "schemas" / "semiconductor-ir-candidate.schema.json").read_text(encoding="utf8"))
_VALIDATOR = Draft202012Validator(SCHEMA)
ANALYSIS_LAYERS = {"syntax", "elaborated"}
APPROVAL_FIELDS = {"approved", "approval", "approvedBy", "reviewId", "lifecycle", "reviewStatus"}


def validate_record(record):
    """Return a list of (rule, message); empty means the record is acceptable."""
    if not isinstance(record, dict):
        return [("IR-FORM", "record must be an object")]
    problems = [("IR-FORM", error.message) for error in _VALIDATOR.iter_errors(record)]
    if problems:
        return problems
    if record["layer"] in ANALYSIS_LAYERS:
        for field in ("snapshotId", "profileId"):
            if field not in record:
                problems.append(("IR-SNAPSHOT", field + " is required for analysis results"))
    for field in sorted(APPROVAL_FIELDS & record.keys()):
        problems.append(("IR-APPROVAL", "common IR records carry no approval flag: " + field))
    origin = record["origin"]
    for span in origin["sourceSpans"]:
        if span["start"] >= span["end"]:
            problems.append(("IR-SPAN", "span start must be below exclusive end"))
    if not origin["sourceSpans"] and "generatedReason" not in origin:
        problems.append(("IR-SPAN", "a record without sourceSpans needs origin.generatedReason"))
    if record["quality"] != "complete" and not record["diagnosticRefs"]:
        problems.append(("IR-QUALITY", "non-complete quality needs diagnosticRefs"))
    return problems


def validate_records(records, diagnostics):
    """Check records plus id uniqueness per (layer, snapshot, profile) and same-version diagnostic refs.

    diagnostics maps diagnostic id -> (snapshotId, profileId).
    """
    problems, seen = [], set()
    for index, record in enumerate(records):
        problems.extend((rule, "[%d] %s" % (index, message)) for rule, message in validate_record(record))
        if problems and problems[-1][1].startswith("[%d] record must" % index):
            continue
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            continue
        key = (record.get("layer"), record.get("snapshotId"), record.get("profileId"), record["id"])
        if key in seen:
            problems.append(("IR-ID", "[%d] duplicate id within layer and snapshot: %s" % (index, record["id"])))
        seen.add(key)
        refs = record.get("diagnosticRefs")
        for ref in refs if isinstance(refs, list) else []:
            if diagnostics.get(ref) != (record.get("snapshotId"), record.get("profileId")):
                problems.append(("IR-XVERSION", "[%d] diagnosticRef missing or from another snapshot/profile: %s" % (index, ref)))
    return problems
