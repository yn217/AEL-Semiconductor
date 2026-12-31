"""Versioned local edits of canonical interaction cases."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3
from threading import Lock

import model_loader
from sael.core.decision_drafts import _path, _json, DecisionDraftConflict
from sael.combination.canonical_combination_read import records
from sael.combination.interaction_cases import validate_interaction


_INIT = Lock()


def source(model):
    with _INIT:
        cached = getattr(model, "_interaction_record_source", None)
        if cached is None:
            operations = records(model, "OperationDefinition")
            cases = records(model, "InteractionCase")
            if not cases:
                raise KeyError("No canonical interaction cases")
            cached = model._interaction_record_source = (operations, cases, model_loader.digest([operations, cases]))
        return cached


def load(model):
    _, _, digest = source(model)
    path = _path(model.root)
    row = None
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='interaction_record_revision'").fetchone():
                row = db.execute("SELECT payload FROM interaction_record_revision WHERE profile=? "
                                 "ORDER BY revision DESC LIMIT 1", (model.profile,)).fetchone()
    if not row:
        return dict(revision=0, baseDigest=digest, snapshotId=model.snapshot_id, records={}, stale=False)
    payload = json.loads(row[0])
    return dict(payload, stale=(payload["baseDigest"], payload["snapshotId"]) != (digest, model.snapshot_id),
                currentBaseDigest=digest)


def validate(model, case, originals, operations):
    if not isinstance(case, dict) or len(_json(case).encode()) > 1024 * 1024:
        raise ValueError("Invalid interaction record")
    model_loader.validate(case)
    if (case["kind"] != "InteractionCase" or case["id"] not in originals or case["profileId"] != model.profile
            or case["baseSnapshotId"] != model.snapshot_id or case["lifecycle"] != "draft"):
        raise ValueError("Interaction identity, snapshot or lifecycle differs")
    validate_interaction(case, operations)
    def check_anchors(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "sourceAnchorRefs" and any(a not in model.resolved or
                        model.records.get(a, {}).get("kind") != "Anchor" for a in child):
                    raise ValueError("Unresolved source anchor")
                check_anchors(child)
        elif isinstance(value, list):
            for child in value:
                check_anchors(child)
    check_anchors(case)
    domain = model.records.get(case["domainRef"], {})
    if (domain.get("kind") != "DomainDefinition" or domain.get("profileId") != model.profile
            or domain.get("lifecycle") == "deprecated"):
        raise ValueError("Unresolved domain")
    bindings = {}
    for binding in case["resourceBindings"]:
        resource = model.records.get(binding["resourceRef"], {})
        if (resource.get("kind") != "ResourceDefinition" or resource.get("domainRef") != case["domainRef"]
                or resource.get("profileId") != model.profile or resource.get("lifecycle") == "deprecated"):
            raise ValueError("Unresolved resource")
        axes = {axis["id"]: set(axis["values"]) for axis in resource["identityAxes"]}
        coordinates = binding["coordinates"]
        if set(coordinates) != set(axes) or any(value not in axes.get(axis, ()) for axis, value in coordinates.items()):
            raise ValueError("Invalid resource coordinates")
        bindings[binding["label"]] = binding["resourceRef"]
    for occurrence in case["occurrences"]:
        operation = operations[occurrence["operationId"]]
        labels = list(occurrence.get("resourceLabels", []))
        if occurrence.get("resourceLabel"):
            labels.append(occurrence["resourceLabel"])
        if any(bindings[label] not in operation["resourceRefs"] for label in labels):
            raise ValueError("Resource not declared by operation")
    for expectation in case["expectations"]:
        for ref in expectation["obligationRefs"]:
            obligation = model.records.get(ref, {})
            if (obligation.get("kind") != "VerificationObligation" or obligation.get("profileId") != model.profile
                    or obligation.get("lifecycle") == "deprecated"):
                raise ValueError("Unresolved verification obligation")
    locations = [item["observable"] for item in case["initialConditions"] + case["expectations"]]
    locations.extend(stimulus["observable"] for step in case["steps"] for stimulus in step["stimuli"])
    for location in locations:
        component = model.records.get(location["componentRef"], {})
        if (component.get("kind") != "Component" or component.get("lifecycle") == "deprecated"
                or model.profile not in component.get("profiles", [])):
            raise ValueError("Unresolved observable component")


def save(model, *, snapshot, base_digest, revision, case, reason, rebase=False, reviewed=None):
    operations, originals, digest = source(model)
    if snapshot != model.snapshot_id or base_digest != digest:
        raise DecisionDraftConflict("Source or snapshot changed")
    if (type(revision) is not int or revision < 0 or type(rebase) is not bool
            or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 2000):
        raise ValueError("Invalid revision or reason")
    validate(model, case, originals, operations)
    request_digest = model_loader.digest([snapshot, base_digest, revision, case, reason.strip(), rebase, reviewed])
    path = _path(model.root)
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS interaction_record_revision "
                   "(profile TEXT, revision INTEGER, payload TEXT NOT NULL, PRIMARY KEY(profile,revision))")
        row = db.execute("SELECT revision,payload FROM interaction_record_revision WHERE profile=? "
                         "ORDER BY revision DESC LIMIT 1", (model.profile,)).fetchone()
        current, previous = (row[0], json.loads(row[1])) if row else (0, None)
        if current != revision:
            # A response may have been lost after commit. Only the exact
            # immediately preceding request can recover its existing receipt.
            if current == revision + 1 and previous and previous.get("requestDigest") == request_digest:
                return previous
            raise DecisionDraftConflict("Draft revision changed")
        changed = bool(previous and (previous["baseDigest"], previous["snapshotId"]) != (digest, snapshot))
        if changed != rebase:
            raise DecisionDraftConflict("Explicit rebase required")
        overrides = dict(previous["records"]) if previous else {}
        if rebase:
            # Every retained override is rebased together. Require explicit
            # acknowledgement of each one, including older drafts without a base.
            if (not isinstance(reviewed, list) or not all(isinstance(k, str) for k in reviewed)
                    or set(reviewed) != set(overrides) | {case["id"]}):
                raise DecisionDraftConflict("Review all retained interaction candidates before rebasing")
            overrides = {key: dict(value, baseSnapshotId=snapshot) for key, value in overrides.items()}
        overrides[case["id"]] = case
        if len(_json(overrides).encode()) > 16 * 1024 * 1024:
            raise ValueError("Draft workspace exceeds size limit")
        if rebase:
            for item in overrides.values():
                validate(model, item, originals, operations)
        bases = {key: dict(originals[key], lifecycle="draft", baseSnapshotId=snapshot) for key in overrides}
        payload = dict(revision=current + 1, baseDigest=digest, snapshotId=snapshot, records=overrides,
                       sourceBases=bases, requestDigest=request_digest,
                       reason=reason.strip(), status="draft", createdAt=datetime.now(timezone.utc).isoformat())
        db.execute("INSERT INTO interaction_record_revision VALUES (?,?,?)", (model.profile, current + 1, _json(payload)))
        return payload
