"""Validation of GapRecord / GapAction / GapApprovalEntry against schemas/gap-record.schema.json.

Pure checks. Nothing here approves, persists or edits a record; approval is
done by gap_approval, history storage by gap_journal.
"""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from gap_review import GapState, next_state

SCHEMA = RESOURCE_ROOT / "contracts/schemas/gap-record.schema.json"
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


def _basis_issues(model, record, kind, *, registered=False):
    # A registered record retains its creation snapshot as provenance.
    # Its current identity, profile and anchors are checked against the loaded
    # model; approval separately requires the reviewer's current snapshot.
    if not isinstance(record, dict) or record.get("kind") != kind or not _validators()[kind].is_valid(record):
        return ["invalid_schema"]
    if record["profileId"] != model.profile:
        return ["snapshot_or_profile"]
    if registered:
        if model.records.get(record["id"]) != record:
            return ["unregistered_record"]
    elif record["baseSnapshotId"] != model.snapshot_id:
        return ["snapshot_or_profile"]
    if any(a not in model.resolved or model.records.get(a, {}).get("kind") != "Anchor"
           for a in record["sourceAnchorRefs"]):
        return ["unresolved_anchor"]
    return []


def gap_record_issues(model, record, other_ids=(), *, registered=False):
    issues = _basis_issues(model, record, "GapRecord", registered=registered)
    if not issues and record["id"] in other_ids:
        issues.append("duplicate_id")
    if not issues and set(record['searchScope']['inspectedUnitRefs']) & set(record['searchScope']['missingUnitRefs']):
        issues.append('search_scope_overlap')
    if not issues and record.get("gapKind") == "spec_missing" and (
            record["searchScope"]["missingUnitRefs"] or not record["searchScope"]["inspectedUnitRefs"]):
        issues.append("spec_missing_scope_incomplete")
    return issues


def gap_state(model, record, digest, *, registered=False):
    """Initial candidate state for a valid, non-expired record; None otherwise."""
    if gap_record_issues(model, record, registered=registered) or status(record) == "expired":
        return None
    scope = record["searchScope"]
    targets = tuple(sorted(json.dumps(t, sort_keys=True, separators=(",", ":")) for t in record["targets"]))
    return GapState(record["id"], record["revision"], digest, record["profileId"], targets,
                    tuple(scope["inspectedUnitRefs"]), tuple(scope["missingUnitRefs"]))


def gap_action_issues(model, action, record, digest, *, registered=False):
    """Check an action's schema and exact gap version binding. Authority is not checked here."""
    issues = _basis_issues(model, action, "GapAction", registered=registered)
    if issues:
        return issues
    if gap_record_issues(model, record, registered=registered):
        return ["invalid_gap_record"]
    if status(record) == "expired":
        return ["gap_expired"]
    if (action["gapRef"], action["gapRevision"], action["gapDigest"]) != (record["id"], record["revision"], digest):
        issues.append("gap_version_mismatch")
    if action["profileId"] != record["profileId"]:
        issues.append("snapshot_or_profile")
    if _invalid_recheck_binding(action):
        issues.append('recheck_evidence_required')
    if registered and any(ref not in model.records for ref in action['relatedRefs']):
        issues.append('unresolved_related_reference')
    previous = action['previousActionId']
    if registered and previous is not None:
        prior = model.records.get(previous, {})
        binding = ('gapRef', 'gapRevision', 'gapDigest', 'profileId')
        if (previous == action['id'] or prior.get('kind') != 'GapAction'
                or any(prior.get(key) != action[key] for key in binding)):
            issues.append('invalid_previous_action')
    return issues


def _invalid_recheck_binding(action):
    """Resolution and recheck must name evidence from the action's snapshot."""
    return action['action'] in ('recheck', 'resolve') and (
        not action.get('evaluationDigest') or not action.get('recheckSnapshotId')
        or action['recheckSnapshotId'] != action['baseSnapshotId'])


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


def invalid_action_chains(actions):
    """Find malformed canonical histories without treating actions as approved."""
    by_id = {a['id']: a for a in actions}
    def basis(a):
        return a['gapRef'], a['gapRevision'], a['gapDigest'], a['profileId']
    children = {}
    for a in actions:
        children.setdefault((basis(a), a['previousActionId']), []).append(a['id'])
    conflicts = {key for ids in children.values() if len(ids) > 1 for key in ids}
    states = {}
    for ident in by_id:
        path, visiting, current = [], set(), ident
        state = ('candidate', 'open')
        while current is not None:
            if current in states:
                state = states[current]
                break
            if current in visiting or current in conflicts or current not in by_id:
                state = None
                break
            visiting.add(current)
            action = by_id[current]
            path.append(current)
            prev = action['previousActionId']
            if (_invalid_recheck_binding(action) or
                    (action['action'] == 'resolve' and prev in by_id and
                     (by_id[prev].get('recheckSnapshotId'), by_id[prev].get('evaluationDigest')) !=
                     (action.get('recheckSnapshotId'), action.get('evaluationDigest')))):
                state = None
                break
            if prev is not None and (prev not in by_id or basis(by_id[prev]) != basis(action)):
                state = None
                break
            current = prev
        for key in reversed(path):
            if state is not None:
                try:
                    state = next_state(state, by_id[key]['action'])
                except ValueError:
                    state = None
            states[key] = state
        if ident not in states:
            states[ident] = None
    return {key for key, state in states.items() if state is None}


def check_canonical(model, record):
    """Check typed links in canonical records without applying a review action."""
    from model_loader import digest
    rid = record["id"]
    for anchor in record["sourceAnchorRefs"]:
        model.ref(rid, anchor, "Anchor")
    if record["profileId"] not in model.profiles:
        model.report("REF-001", rid, "Unknown gap profile")
    if record["kind"] == "GapRecord":
        scope = record['searchScope']
        if set(scope['inspectedUnitRefs']) & set(scope['missingUnitRefs']):
            model.report('REF-001', rid, 'A search unit cannot be both inspected and missing')
        for ref in record["requirementRefs"]:
            model.ref(rid, ref, "Requirement")
        for ref in record["searchScope"]["artifactRefs"]:
            model.ref(rid, ref, "Artifact")
        for target in record["targets"]:
            if target["kind"] == "decision_cell":
                table = model.ref(rid, target["tableRef"], "DecisionTable")
                if table:
                    axes = {a["id"]: {p["id"] for p in a["partitions"]} for a in table["axes"]}
                    if (table.get("profileId") != record["profileId"]
                            or set(target["selections"]) != set(axes)
                            or target["outputId"] not in {o["id"] for o in table["outputs"]}
                            or any(a not in axes or p not in axes[a] for a, p in target["selections"].items())):
                        model.report("REF-001", rid, "Unknown decision cell")
            else:
                case = model.ref(rid, target["caseRef"], "InteractionCase")
                if case:
                    if case.get("profileId") != record["profileId"]:
                        model.report("REF-001", rid, "Interaction case profile differs from gap")
                    if target["expectationId"] not in {e["id"] for e in case["expectations"]}:
                        model.report("REF-001", rid, "Unknown interaction expectation")
    else:
        if _invalid_recheck_binding(record):
            model.report('REV-002', rid, 'Current recheck evidence required')
        for ref in record['relatedRefs']:
            model.ref(rid, ref)
        gap = model.ref(rid, record["gapRef"], "GapRecord")
        if gap and (gap["revision"] != record["gapRevision"] or digest(gap) != record["gapDigest"]
                    or gap["profileId"] != record["profileId"]):
            model.report("REF-001", rid, "Gap revision, digest or profile changed")
        if record["previousActionId"]:
            prev = model.ref(rid, record["previousActionId"], "GapAction")
            if prev and (prev["gapRef"] != record["gapRef"] or prev["id"] == rid):
                model.report("REV-002", rid, "Gap action history conflict")
        if hasattr(model, 'by_kind'):
            if not hasattr(model, '_invalid_gap_action_chains'):
                model._invalid_gap_action_chains = invalid_action_chains(model.by_kind.get('GapAction', ()))
            if rid in model._invalid_gap_action_chains:
                model.report('REV-002', rid, 'Invalid or branched gap action history')
