"""EXT-101 design decision read records (docs/design-intent-rule-contract.md). CANDIDATE contract, not adopted.

Read-only: decisions never change Requirement records and never create requirements. Rationale is kept apart
from the decision and from source anchors; an unconfirmed rationale is the literal "unknown", never AI-filled.
"""

from sael.project.resources import RESOURCE_ROOT
import json

UNKNOWN = "unknown"
_SCHEMA = json.loads((RESOURCE_ROOT / "contracts" / "schemas" / "design-decision-candidate.schema.json").read_text(encoding="utf-8"))


def _scope(decision):
    return (decision["profileId"], decision["componentRef"], decision["instancePath"])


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


def read_records(decisions, requirements=None, anchors=None):
    """Group by decision id; mark the highest revision `current`, older ones `superseded`.

    Returns {"rows": [...], "diagnostics": [...]}. Invalid or duplicate-revision decisions are diagnosed
    and not shown as rows. requirementRefs matching no known requirement are listed as unresolved.
    """
    known = None if requirements is None else {r["id"] for r in requirements}
    known_anchors = None if anchors is None else {r["id"] for r in anchors}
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
    by_revision = {(d["id"], d["revision"]): d for d in valid}
    invalid_links, unresolved_links = set(), set()
    for key, d in by_revision.items():
        ref = d["supersedesRef"]
        if not ref:
            continue
        target = (ref["id"], ref["revision"])
        if target not in by_revision:
            unresolved_links.add(key)
            diagnostics.append({"id": key[0], "revision": key[1], "status": "unresolved", "errors": ["supersedesRef unavailable"]})
        elif _scope(by_revision[target]) != _scope(d):
            invalid_links.add(key)
        seen, cursor = set(), key
        while cursor in by_revision:
            if cursor in seen:
                invalid_links.add(key)
                break
            seen.add(cursor)
            link = by_revision[cursor]["supersedesRef"]
            if not link:
                break
            cursor = (link["id"], link["revision"])
    # An otherwise valid successor cannot establish a current chain through
    # an unavailable or invalid predecessor.
    for key in by_revision:
        cursor, seen = key, set()
        while cursor in by_revision and cursor not in seen:
            if cursor in unresolved_links or cursor in invalid_links:
                unresolved_links.add(key)
                break
            seen.add(cursor)
            ref = by_revision[cursor]["supersedesRef"]
            if not ref:
                break
            cursor = (ref["id"], ref["revision"])
    for key in sorted(invalid_links):
        diagnostics.append({"id": key[0], "revision": key[1], "status": "invalid", "errors": ["supersedesRef cycle or scope mismatch"]})
    valid = [d for d in valid if (d["id"], d["revision"]) not in invalid_links]
    replaced = {(r["id"], r["revision"]) for d in valid if (r := d["supersedesRef"])}
    rows = []
    for d in sorted(valid, key=lambda x: (x["id"], -x["revision"])):
        chosen = next((a for a in d["alternatives"] if a["id"] == d["selectedAlternativeId"]), None)
        rows.append({
            "id": d["id"], "revision": d["revision"], "title": d["title"],
            "owner": d["owner"], "profileId": d["profileId"], "componentRef": d["componentRef"],
            "instancePath": d["instancePath"], "question": d["question"],
            "alternatives": [dict(a) for a in d["alternatives"]],
            "selectedAlternativeId": d["selectedAlternativeId"], "supersedesRef": d["supersedesRef"],
            "version": ("unknown" if (d["id"], d["revision"]) in unresolved_links
                        else "current" if d["revision"] == latest[d["id"]] and (d["id"], d["revision"]) not in replaced
                        else "superseded"),
            "decision": chosen["description"] if chosen else "undecided",
            "rejected": [{"id": a["id"], "reason": a["tradeoffs"]} for a in d["alternatives"] if a["disposition"] == "rejected"],
            "rationale": d["rationale"], "rationaleKnown": d["rationale"] != UNKNOWN,
            "rationaleConfirmed": False,
            "sourceAnchorRefs": list(d["sourceAnchorRefs"]), "requirementRefs": list(d["requirementRefs"]),
            "assumptionRefs": list(d["assumptionRefs"]),
            "unresolvedRequirementRefs": [r for r in d["requirementRefs"] if known is not None and r not in known],
            "unresolvedSourceAnchorRefs": [r for r in d["sourceAnchorRefs"] if known_anchors is not None and r not in known_anchors],
            "approval": "not_evaluated",
        })
    return {"rows": rows, "diagnostics": diagnostics}
