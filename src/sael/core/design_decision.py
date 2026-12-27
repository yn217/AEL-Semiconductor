"""EXT-101 design decision read records (docs/design-intent-rule-contract.md). CANDIDATE contract, not adopted.

Read-only: decisions never change Requirement records and never create requirements. Rationale is kept apart
from the decision and from source anchors; an unconfirmed rationale is the literal "unknown", never AI-filled.
"""

from sael.project.resources import RESOURCE_ROOT
import json
from pathlib import Path

UNKNOWN = "unknown"
_SCHEMA = json.loads((RESOURCE_ROOT / "contracts" / "schemas" / "design-decision-candidate.schema.json").read_text(encoding="utf-8"))


def validate(decision):
    """Return a list of error strings (empty = valid)."""
    from jsonschema import Draft202012Validator
    errors = [e.message for e in Draft202012Validator(_SCHEMA).iter_errors(decision)]
    if errors:
        return errors
    alts = decision["alternatives"]
    ids = [a["id"] for a in alts]
    if len(set(ids)) != len(ids):
        errors.append("duplicate alternative id")
    selected = [a for a in alts if a["disposition"] == "selected"]
    if len(selected) > 1:
        errors.append("at most one alternative may be selected")
    chosen = decision["selectedAlternativeId"]
    if chosen is None and selected:
        errors.append("selectedAlternativeId is null but an alternative is selected")
    if chosen is not None and [a["id"] for a in selected] != [chosen]:
        errors.append("selectedAlternativeId must match the single selected alternative")
    for a in alts:
        if a["disposition"] == "rejected" and not a["tradeoffs"].strip():
            errors.append(f"rejected alternative {a['id']} requires a reason in tradeoffs")
    ref = decision["supersedesRef"]
    if ref and ref["id"] == decision["id"] and ref["revision"] >= decision["revision"]:
        errors.append("supersedesRef must point to an earlier revision")
    return errors


def read_records(decisions, requirements=None):
    """Group by decision id; mark the highest revision `current`, older ones `superseded`.

    Returns {"rows": [...], "diagnostics": [...]}. Invalid or duplicate-revision decisions are diagnosed
    and not shown as rows. requirementRefs matching no known requirement are listed as unresolved.
    """
    known = None if requirements is None else {r["id"] for r in requirements}
    diagnostics, valid, counts, latest = [], [], {}, {}
    for d in decisions:
        if (isinstance(d, dict) and isinstance(d.get("id"), str) and d["id"]
                and type(d.get("revision")) is int and d["revision"] > 0):
            latest[d["id"]] = max(latest.get(d["id"], 0), d["revision"])
        errs = validate(d)
        if errs:
            diagnostics.append({"id": d.get("id") if isinstance(d, dict) else None, "status": "invalid", "errors": errs})
        else:
            valid.append(d)
            key = (d["id"], d["revision"])
            counts[key] = counts.get(key, 0) + 1
    dup = {k for k, n in counts.items() if n > 1}
    for id_, rev in sorted(dup):
        diagnostics.append({"id": id_, "revision": rev, "status": "invalid", "errors": ["duplicate revision"]})
    valid = [d for d in valid if (d["id"], d["revision"]) not in dup]
    rows = []
    for d in sorted(valid, key=lambda x: (x["id"], -x["revision"])):
        chosen = next((a for a in d["alternatives"] if a["id"] == d["selectedAlternativeId"]), None)
        rows.append({
            "id": d["id"], "revision": d["revision"], "title": d["title"],
            "version": "current" if d["revision"] == latest[d["id"]] else "superseded",
            "decision": chosen["description"] if chosen else "undecided",
            "rejected": [{"id": a["id"], "reason": a["tradeoffs"]} for a in d["alternatives"] if a["disposition"] == "rejected"],
            "rationale": d["rationale"], "rationaleConfirmed": d["rationale"] != UNKNOWN,
            "sourceAnchorRefs": list(d["sourceAnchorRefs"]), "requirementRefs": list(d["requirementRefs"]),
            "unresolvedRequirementRefs": [r for r in d["requirementRefs"] if known is not None and r not in known],
            "approval": "not_evaluated",
        })
    return {"rows": rows, "diagnostics": diagnostics}
