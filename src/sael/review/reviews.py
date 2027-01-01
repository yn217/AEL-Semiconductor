"""Append-only sidecar writes. The HTTP layer confirms the user and holds the write lock."""
import getpass
import hashlib
import json
import os
import re
import tempfile
import uuid
from copy import copy, deepcopy
from collections import ChainMap, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import model_loader as loader
import security_confidentiality
import source_completeness
import verification_pattern_detail as vpd


class Conflict(ValueError):
    """The caller must reload and reconfirm the change."""


class _TrialResolved:
    """Read published resolutions without copying them; isolate new resolutions."""
    def __init__(self, published):
        self.published = published
        self.added = set()

    def __contains__(self, key):
        return key in self.added or key in self.published

    def add(self, key):
        self.added.add(key)


def _validation_trial(model):
    """Overlay only writes made by proposal validators onto the immutable snapshot."""
    trial = copy(model)
    trial.diagnostics = []
    trial.records = ChainMap({}, model.records)
    trial.resolved = _TrialResolved(model.resolved)
    trial.anchor_spans = ChainMap({}, model.anchor_spans)
    trial.valid_traces = set()
    return trial


def _save(path, record):
    raw = (json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    if len(raw) > 4 * 1024**2:
        raise ValueError("Record exceeds 4 MiB")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


SIDECAR_WRITE_KINDS = ("Review", "Trace", "VerificationPattern", "Requirement", "Anchor")


def _check_sidecar_write(model, body, record, anchors):
    """Gate a sidecar write on kind, expectedSnapshotId and (for reviews) targetDigest."""
    for item in [record, *anchors]:
        if "targetDigest" in body and item is record:
            expected = body["targetDigest"]
            current = model.target_digest(body["targetId"])
        else:
            expected = current = loader.digest(item)
        status, reason = security_confidentiality.check_write(
            item["kind"], SIDECAR_WRITE_KINDS, body.get("expectedSnapshotId"), model.snapshot_id,
            expected, current)
        if status == "conflict":
            raise Conflict(reason)
        if status != "ok":
            raise ValueError(reason)


def _publish(model, record, anchors):
    """Only the final publication step makes validated records visible to the loader."""
    sidecar = loader.safe_path(model.root, model.config["roots"]["sidecar"])
    if not sidecar.is_dir() or sidecar == model.root or model.ignored(sidecar):
        raise ValueError("Missing or unsafe sidecar directory")
    folder_name = {"Review": "reviews", "VerificationPattern": "patterns", "Requirement": "requirements"}.get(record["kind"], "traces")
    folder = loader.safe_path(sidecar, folder_name)
    if model.ignored(folder):
        raise ValueError("Destination is ignored")
    folder.mkdir(exist_ok=True)
    destination = loader.safe_path(folder, record["id"] + ("" if anchors else ".json"))
    if destination.exists():
        raise Conflict("Record already exists")
    if model.ignored(destination):
        raise ValueError("Destination is ignored")
    # Stage outside the sidecar tree so a simultaneous index build cannot see
    # individual members of a multi-file proposal before its atomic rename.
    with tempfile.TemporaryDirectory(dir=sidecar.parent, prefix=".sael-staging-") as tmp:
        stage = Path(tmp) / "records"
        try:
            if anchors:
                stage.mkdir()
                for item in [record, *anchors]:
                    name = item["id"] + ".json"
                    if model.ignored(loader.safe_path(destination, name)):
                        raise ValueError("Member of proposal is ignored")
                    _save(loader.safe_path(stage, name), item)
                stage.rename(destination)
            else:
                _save(stage, record)
                # Unlike replace(), link() fails if an external writer won the race.
                os.link(stage, destination)
        except FileExistsError as exc:
            raise Conflict("Record already exists") from exc


def _require_new(model, item, kind):
    if not isinstance(item, dict) or item.get("kind") != kind:
        raise ValueError(f"Expected a {kind}")
    loader.validate(item)
    if item["lifecycle"] != "draft" or item["revision"] != 1:
        raise ValueError("Only new draft records are accepted")
    if item["id"] in model.records:
        raise Conflict("ID already exists")


def _history(model, target):
    if not hasattr(model, "_review_index"):
        grouped = defaultdict(list)
        for item in model.by_kind.get("Review", []):
            grouped[item["targetId"]].append(item)
        model._review_index = grouped
    records = model._review_index.get(target, [])
    children = {}
    for item in records:
        key = item["previousReviewId"]
        if key in children:
            raise Conflict("Branched review chain")
        children[key] = item
    head = None
    while head in children:
        head = children.pop(head)["id"]
    if children:
        raise Conflict("Broken review chain")
    return head


def _eligible(model, trace):
    if trace["id"] not in model.valid_traces or not trace["rationale"].strip():
        return False
    endpoints = [model.records.get(trace[k]["id"]) for k in ("from", "to")]
    if any(not item or item["lifecycle"] == "deprecated" for item in [trace, *endpoints]):
        return False
    ids = [a["anchorId"] for a in trace["anchors"]]
    for endpoint in endpoints:
        ids.extend(endpoint.get("sourceAnchors", []))
    return all(key in model.resolved and model.records[key]["lifecycle"] != "deprecated" for key in ids)


def _parent_exists(model, item):
    parent = item.get("parent") if item.get("kind") == "Requirement" else None
    return not parent or parent in model.records


def _lacks_specification_basis(model, item):
    return item.get("kind") == "Requirement" and not source_completeness.anchor_basis(
        model, item.get("sourceAnchors", []))["approvable"]


_TRACE_REVIEW_FIELDS = ("from", "to", "relation", "role", "rationale", "anchors", "scope",
                        "title", "revision", "lifecycle", "owner", "origin", "proposalMetadata")


def _review_sources(model, target):
    """Capture the source versions behind all transitive review anchors."""
    dependencies = sorted(model.review_dependencies(target))
    sources = {}
    for key in dependencies:
        record = model.records.get(key, {})
        artifact = record.get("artifact") if record.get("kind") == "Anchor" else None
        if artifact:
            source = model.sources.get(artifact)
            sources[key] = dict(artifactId=artifact, hash=source.hash if source else None,
                                resolved=key in model.resolved)
            section = model.spec_basis_digest(key)
            if section is not None:
                sources[key]["sectionDigest"] = section
    return sources


def _trace_review_basis(model, trace):
    """Keep the reviewed fields and dependency fingerprints with the immutable review."""
    dependencies = sorted(model.review_dependencies(trace["id"]))
    return dict(fields={key: deepcopy(trace.get(key)) for key in _TRACE_REVIEW_FIELDS},
                dependencies={key: loader.digest(model.records.get(key)) for key in dependencies},
                sources=_review_sources(model, trace["id"]))


def _trace_review_changes(model, trace, review):
    old = review.get("extensions", {}).get("traceReviewBasis")
    if not isinstance(old, dict) or any(not isinstance(old.get(section), dict)
                                       for section in ("fields", "dependencies", "sources")):
        return None
    current = _trace_review_basis(model, trace)
    return {section: {key: dict(previous=old.get(section, {}).get(key), current=current[section].get(key))
                      for key in sorted(set(old.get(section, {})) | set(current[section]))
                      if (section != "fields" or key in old[section])
                      and old.get(section, {}).get(key) != current[section].get(key)}
            for section in ("fields", "dependencies", "sources")}


def _source_review_changes(model, key, review):
    """Expose the source versions behind a stale non-trace approval."""
    old = review.get("extensions", {}).get("reviewSourceBasis")
    if not isinstance(old, dict):
        return None
    current = _review_sources(model, key)
    changes = {anchor: dict(previous=old.get(anchor), current=current.get(anchor))
               for anchor in sorted(set(old) | set(current))
               if old.get(anchor) != current.get(anchor)}
    return dict(sources=changes)


def _unrefreshed_spec_basis(model, target):
    """Require refreshed source evidence before re-approving a stale review."""
    for key in model.review_dependencies(target):
        anchor = model.records.get(key, {})
        artifact = anchor.get("artifact")
        if (anchor.get("kind") != "Anchor" or
                model.records.get(artifact, {}).get("artifactKind") != "spec"):
            continue
        source = model.sources.get(artifact)
        if source and anchor.get("snapshot", {}).get("contentHash") not in (source.hash, source.lf_hash):
            return True
    return False


def describe(model, trace, *, include_digest=True):
    key = trace["id"]
    if trace.get("kind") == "Trace":
        allowed = _eligible(model, trace)
    else:
        allowed = (trace.get("kind") in {"Requirement", "VerificationPattern", "VerificationObligation", "Waiver"}
                   and model.profile in loader.profiles(trace)
                   and trace.get("lifecycle") != "deprecated"
                   and set(trace.get("sourceAnchors", [])) <= model.resolved)
    allowed = (allowed and model.review_sources_resolved(key) and _parent_exists(model, trace)
               and not _lacks_specification_basis(model, trace))
    state = "proposed"
    try:
        previous = _history(model, key)
    except Conflict:
        previous, allowed, state = None, False, "stale"
    if previous:
        state = model.reviews.get(key, {}).get("decision", "stale")
        if state == "approved" and not allowed:
            state = "stale"
        if state == "stale" and _unrefreshed_spec_basis(model, key):
            allowed = False
    head = model.records.get(previous) if previous else None
    if head and state == "proposed" and head.get("reproposalOf"):
        state = "reproposed"
    if trace.get("kind") == "Trace" and key not in model.valid_traces and state in ("proposed", "reproposed"):
        state = "invalid"
    result = dict(reviewState=state, canApprove=allowed, previousReviewId=previous)
    if head:
        result["reviewReason"] = head.get("reason", "")
        result["reviewDecision"] = head["decision"]
        if trace.get("kind") == "Trace" and (state == "stale" or head.get("targetDigest") != model.target_digest(key)):
            result["reviewChanges"] = _trace_review_changes(model, trace, head)
        elif trace.get("kind") != "Trace" and state == "stale":
            result["reviewChanges"] = _source_review_changes(model, key, head)
    if head and head.get("reproposalOf"):
        result["reproposalOf"] = head["reproposalOf"]
        origin = model.records.get(head["reproposalOf"])
        if origin and origin.get("kind") == "Review":
            result["reproposalOrigin"] = {k: origin[k] for k in
                ("id", "targetId", "targetDigest", "decision", "reason")}
        basis = head.get("extensions", {}).get("reproposalBasis")
        if basis:
            result["reproposalBasis"] = basis
    if include_digest:
        result["targetDigest"] = model.target_digest(key)
    return result


def affected_links_for_spec_change(model, spec_id):
    return [dict(describe(model, trace), traceId=trace["id"])
            for trace in model.by_kind.get("Trace", []) if trace["from"]["id"] == spec_id]


_CONTENT_IGNORED = {"id", "revision", "lifecycle", "owner", "reviewer", "title", "extensions", "schemaVersion"}


def _same_content(old, new):
    return (isinstance(old, dict) and isinstance(new, dict)
            and {k: v for k, v in old.items() if k not in _CONTENT_IGNORED}
            == {k: v for k, v in new.items() if k not in _CONTENT_IGNORED})


def _target_identity(item, profile):
    """Scope of a reviewed target, retained independently of later edits."""
    return dict(profileId=profile, kind=item.get("kind"),
                scope={k: deepcopy(item.get(k)) for k in
                       ("componentRef", "instancePath", "parent", "scope", "profiles")})


def _check_reproposal_scope(model, rejected, target_id):
    old_target = model.records.get(rejected["targetId"])
    new_target = model.records.get(target_id)
    ext = rejected.get("extensions", {})
    identity = ext.get("targetIdentity")
    if not old_target or not new_target or ext.get("profileId") != model.profile:
        raise ValueError("Historical target or profile is unresolved")
    if identity is None:
        if model.target_digest(rejected["targetId"]) != rejected["targetDigest"]:
            raise ValueError("Historical target identity is unavailable")
        identity = _target_identity(old_target, model.profile)
    if identity != _target_identity(new_target, model.profile):
        raise ValueError("Reproposal target kind or scope differs from the origin")


def _reproposal_origin(model, body, previous):
    origin = body.get("reproposalOf")
    if origin is None:
        return None
    rejected = model.records.get(origin)
    if not rejected or rejected["kind"] != "Review" or rejected["decision"] not in {"rejected", "deferred"}:
        raise ValueError("reproposalOf must name a rejected or deferred review")
    _check_reproposal_scope(model, rejected, body["targetId"])
    if rejected["targetDigest"] == body["targetDigest"]:
        raise ValueError("A reproposal needs a changed candidate; the rejected digest is unchanged")
    if _same_content(model.records.get(rejected["targetId"]), model.records.get(body["targetId"])):
        raise ValueError("Same content under a new ID is a repeat, not a reproposal")
    if previous and previous == origin:
        raise ValueError("Re-evaluate a changed candidate before reproposing")
    return origin


def _reproposal_basis(model, item, origin):
    changes = _trace_review_changes(model, item, origin) if item["kind"] == "Trace" else None
    return dict(originReviewId=origin["id"], targetId=origin["targetId"], changes=changes)


def rejection_ledger(model):
    """Every rejected or deferred review, including superseded ones, with its reproposals."""
    by_origin = defaultdict(list)
    for item in model.by_kind.get("Review", []):
        if item.get("reproposalOf"):
            by_origin[item["reproposalOf"]].append(item)
    return [dict(reviewId=item["id"], targetId=item["targetId"], decision=item["decision"],
                 reason=item["reason"], reviewer=item["reviewer"],
                 reproposals=[dict(reviewId=r["id"], targetId=r["targetId"], reason=r["reason"])
                              for r in by_origin.get(item["id"], [])])
            for item in model.by_kind.get("Review", []) if item["decision"] in {"rejected", "deferred"}]


def _review(model, body):
    key = body["targetId"]
    item = model.records.get(key)
    if not item or item["kind"] not in {"Trace", "Requirement", "VerificationPattern", "VerificationObligation", "Waiver"}:
        raise ValueError("Unknown or unsupported review target")
    if model.profile not in loader.profiles(item) or body["targetDigest"] != model.target_digest(key):
        raise Conflict("Target digest or profile changed")
    previous = _history(model, key)
    origin = _reproposal_origin(model, body, previous)
    if body["decision"] not in {"approved", "rejected", "deferred"} | ({"proposed"} if origin else set()):
        raise ValueError("Invalid decision")
    if body["decision"] == "approved":
        if _unrefreshed_spec_basis(model, key):
            raise ValueError("Refresh the specification source evidence before approval")
        if item["kind"] == "Trace" and not _eligible(model, item):
            raise ValueError("Trace is invalid or its anchors are unresolved")
        if item["lifecycle"] == "deprecated" or not model.review_sources_resolved(key) or not _parent_exists(model, item):
            raise ValueError("Inactive or unresolved target")
        if _lacks_specification_basis(model, item):
            raise ValueError("Requirement needs specification evidence; RTL anchors alone cannot approve it")
        if item["kind"] == "VerificationPattern" and any(vpd.is_tbd(c.get("expected")) for c in item.get("expected", [])):
            raise ValueError("Pattern has TBD expected values and cannot be approved")
    reviewer = getpass.getuser()
    record = dict(schemaVersion=1, id="REV-" + uuid.uuid4().hex.upper(), title="Review " + key,
                  kind="Review", revision=1, lifecycle="reviewed", owner=reviewer, reviewer=reviewer,
                  reviewedAt=datetime.now(timezone.utc).isoformat(), targetId=key,
                  decision=body["decision"], reason=body["reason"].strip(), previousReviewId=previous,
                  targetDigest=body["targetDigest"], profileDigest=loader.digest(model.profiles[model.profile]),
                  extensions={"snapshotId": model.snapshot_id, "profileId": model.profile,
                              "targetIdentity": _target_identity(item, model.profile)})
    if item["kind"] == "Trace":
        record["extensions"]["traceReviewBasis"] = _trace_review_basis(model, item)
    else:
        record["extensions"]["reviewSourceBasis"] = _review_sources(model, key)
    if origin:
        record["reproposalOf"] = origin
        record["extensions"]["reproposalBasis"] = _reproposal_basis(model, item, model.records[origin])
    loader.validate(record)
    return record


def _upgrade_sv_anchor(model, anchor):
    """Use an exact AST locator when the selected range uniquely names a node."""
    if anchor.get("anchorKind") != "range" or anchor.get("locator", {}).get("type") != "range":
        return
    artifact = model.records.get(anchor.get("artifact"), {})
    if (artifact.get("artifactKind") not in {"rtl", "sva", "uvm", "test", "checker"}
            or not artifact.get("path", "").lower().endswith((".sv", ".svh"))):
        return
    try:
        from sv_adapter import MAX_BYTES, SELECTIVE_INDEX_BYTES, module_units, parse_module
        art = artifact["id"]
        source = model.sources[art]
        if source.stamp[2] > min(MAX_BYTES, SELECTIVE_INDEX_BYTES):
            span = anchor["snapshot"]["span"]
            start = source.byte_offset(span["startLine"], span["startColumn"])
            end = source.byte_offset(span["endLine"], span["endColumn"])
            units = model.sv_unit_ranges.get(art)
            if units is None:
                if hasattr(model, "sv_units"):
                    units = model.sv_units(art)
                else:
                    units = model.sv_unit_ranges[art] = module_units(source)
            # Navigation stores pairs in sv_unit_lookup. Review needs names
            # and a separate index so neither consumer can misread the other.
            lookup = model.sv_review_unit_lookup.get(art)
            if lookup is None:
                rows = sorted((a, b, name) for name, ranges in units.items() for a, b, _, _ in ranges)
                if any(rows[i][0] < rows[i-1][1] for i in range(1, len(rows))):
                    return
                lookup = model.sv_review_unit_lookup.setdefault(art, ([row[0] for row in rows], rows))
            from bisect import bisect_right
            starts, rows = lookup
            position = bisect_right(starts, start) - 1
            if position < 0 or not start < end <= rows[position][1]:
                return
            name = rows[position][2]
            ranges = units[name]
            if len(ranges) != 1:
                return
            index = model.sv_module_indexes.get_or_build(
                (art, name), lambda: parse_module(source, name, unit_ranges=ranges))
        else:
            index = model.sv_indexes.get(art)
            if index is None:
                index = model.sv_index(art)
    except (ImportError, KeyError, ValueError):
        return
    locator = index.bind([anchor]).get(anchor["id"])
    if not locator:
        return
    candidate = dict(anchor, anchorKind="sv_ast", locator=locator)
    result = index.resolve([candidate])[anchor["id"]]
    if result["status"] != "resolved":
        return
    anchor.update(anchorKind="sv_ast", locator=locator,
                  snapshot=dict(anchor["snapshot"], span=result["span"]))


def _proposal(model, raw, *, allow_ast_upgrade=None):
    record = deepcopy(raw)
    _require_new(model, record, "Trace")
    if allow_ast_upgrade is None:
        allow_ast_upgrade = record.get("origin") != "ai"
    if record["scope"] != [model.profile] or not record["rationale"].strip():
        raise ValueError("Proposals require the current profile and rationale")
    anchors = record.get("extensions", {}).pop("newAnchors", [])
    if not isinstance(anchors, list):
        raise ValueError("Expected an array of new anchors")
    if record.get("extensions") == {}:
        del record["extensions"]
    # Share source indexes and immutable records. Isolate only the fields that
    # the model validators mutate so a bad proposal cannot affect browsing.
    trial = _validation_trial(model)
    trial.records[record["id"]] = record
    refs = {link["anchorId"] for link in record["anchors"]}
    if len(refs) != len(record["anchors"]):
        raise ValueError("Duplicate anchor reference")
    for anchor in anchors:
        _require_new(trial, anchor, "Anchor")
        if anchor["id"] not in refs:
            raise ValueError("Unused anchor")
        if allow_ast_upgrade:
            _upgrade_sv_anchor(trial, anchor)
        trial.records[anchor["id"]] = anchor
        trial.check_anchor(anchor)
    trial.check_trace(record)
    if trial.diagnostics:
        raise ValueError(trial.diagnostics[0]["message"])
    if not _eligible(trial, record):
        raise ValueError("Unresolved proposal")
    return record, anchors


def _pattern_proposal(model, raw, reason):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("Saving a pattern draft requires a review reason")
    record = deepcopy(raw)
    _require_new(model, record, "VerificationPattern")
    if model.profile not in record.get("profiles", []):
        raise ValueError("Pattern draft is outside the current profile")
    provenance = record.get("extensions", {}).get("aiProposal")
    if (not isinstance(provenance, dict) or provenance.get("status") != "candidate"
            or not all(isinstance(provenance.get(key), str) and provenance[key].strip()
                       for key in ("taskId", "modelId", "templateVersion", "generatedAt", "inputDigest",
                                   "snapshotId", "profileId"))):
        raise ValueError("Only a validated AI candidate can be saved through this route")
    if provenance["snapshotId"] != model.snapshot_id or provenance["profileId"] != model.profile:
        raise Conflict("Pattern candidate snapshot or profile changed")
    trial = _validation_trial(model)
    trial.records[record["id"]] = record
    trial.check_pattern(record)
    if trial.diagnostics:
        raise ValueError(trial.diagnostics[0]["message"])
    record["extensions"]["candidateReview"] = {
        "reviewer": getpass.getuser(), "reviewedAt": datetime.now(timezone.utc).isoformat(),
        "reason": reason.strip(), "snapshotId": model.snapshot_id,
    }
    loader.validate(record)
    return record


def _requirement_proposal(model, raw, anchors, reason):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("Saving a requirement draft requires a review reason")
    record = deepcopy(raw)
    _require_new(model, record, "Requirement")
    if model.profile not in record.get("applicability", {}).get("profiles", []):
        raise ValueError("Requirement draft is outside the current profile")
    provenance = record.get("extensions", {}).get("aiProposal")
    if (not isinstance(provenance, dict) or provenance.get("status") != "candidate"
            or not all(isinstance(provenance.get(key), str) and provenance[key].strip()
                       for key in ("taskId", "modelId", "templateVersion", "generatedAt", "inputDigest"))
            or provenance.get("snapshotId", model.snapshot_id) != model.snapshot_id):
        raise ValueError("Only a validated AI candidate can be saved through this route")
    if not isinstance(anchors, list) or len(anchors) != 1 or anchors[0].get("id") not in record["sourceAnchors"]:
        raise ValueError("Requirement candidate must include its exact source anchor")
    trial = _validation_trial(model); trial.records[record["id"]] = record
    trial.records[anchors[0]["id"]] = anchors[0]
    _require_new(model, anchors[0], "Anchor")
    artifact = model.records.get(anchors[0].get("artifact"), {})
    if artifact.get("artifactKind") != "spec":
        raise ValueError("Requirement evidence must point to a registered specification artifact")
    trial.check_anchor(anchors[0])
    if trial.diagnostics or anchors[0]["id"] not in trial.resolved:
        raise ValueError(trial.diagnostics[0]["message"] if trial.diagnostics else "Requirement evidence anchor is unresolved")
    from task_router import _span_text
    source = model.sources.get(anchors[0]["artifact"])
    quote = provenance.get("sourceQuote")
    if not isinstance(quote, str) or quote != _span_text(source, anchors[0]["snapshot"]["span"]):
        raise ValueError("Requirement evidence quote does not match the registered source snapshot")
    record["extensions"]["candidateReview"] = {
        "reviewer": getpass.getuser(), "reviewedAt": datetime.now(timezone.utc).isoformat(),
        "reason": reason.strip(), "snapshotId": model.snapshot_id,
    }
    loader.validate(record)
    return record, anchors


def write_manual_requirement(model, body):
    fields = {"expectedSnapshotId", "profileId", "artifactId", "contentHash", "span",
              "id", "title", "statement", "scope", "parent", "condition", "acceptance", "reason"}
    if not isinstance(body, dict) or not fields <= set(body) or set(body) - fields - {"requestId", "revises"}:
        raise ValueError("Invalid manual requirement request")
    request_id = body.get("requestId")
    request_digest = None
    if "requestId" in body:
        if (not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,128}", request_id)
                or not isinstance(body["id"], str)):
            raise ValueError("Invalid manual requirement request ID")
        request_digest = hashlib.sha256(loader.canonical_bytes(body)).hexdigest()
        existing = model.records.get(body["id"], {})
        receipt = existing.get("extensions", {}).get("manualDraft", {})
        if isinstance(receipt, dict) and receipt.get("requestId") == request_id:
            if (existing.get("kind") != "Requirement" or receipt.get("requestDigest") != request_digest
                    or body["profileId"] != model.profile):
                raise Conflict("Manual requirement request ID reused")
            return existing["id"]
    if body["expectedSnapshotId"] != model.snapshot_id or body["profileId"] != model.profile:
        raise Conflict("Snapshot or profile changed")
    if model.fatal or any(d["ruleId"] == "ID-001" for d in model.diagnostics):
        raise ValueError("Resolve invalid sidecars or duplicate IDs before writing")
    predecessor = None
    if "revises" in body:
        ref = body["revises"]
        if not isinstance(ref, str) or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", ref) or ref == body["id"]:
            raise ValueError("Invalid predecessor requirement ID")
        predecessor = model.records.get(ref, {})
        if (predecessor.get("kind") != "Requirement" or predecessor.get("lifecycle") == "deprecated"
                or model.profile not in predecessor.get("applicability", {}).get("profiles", [])):
            raise Conflict("Predecessor is unavailable in this profile")
    if not isinstance(body["reason"], str) or not body["reason"].strip() or len(body["reason"]) > 2000:
        raise ValueError("A review reason is required")
    artifact = model.records.get(body["artifactId"], {})
    source = model.sources.get(body["artifactId"])
    if (artifact.get("artifactKind") != "spec" or model.profile not in artifact.get("profiles", [])
            or not source or source.hash != body["contentHash"]):
        raise Conflict("Specification source changed")
    span = body["span"]
    keys = ("startLine", "startColumn", "endLine", "endColumn")
    if not isinstance(span, dict) or set(span) != set(keys):
        raise ValueError("Invalid source span")
    quote = source.range_text(*(span[k] for k in keys))
    anchor_id = "ANC-" + uuid.uuid4().hex.upper()
    anchor = dict(schemaVersion=1, id=anchor_id, title=artifact["path"] + " source",
        revision=1, lifecycle="draft", owner=getpass.getuser(), kind="Anchor",
        artifact=artifact["id"], anchorKind="range",
        locator=dict(type="range", textHash=hashlib.sha256(quote.encode("utf8")).hexdigest()),
        snapshot=dict(contentHash=source.hash, span=span))
    parent = body["parent"]
    if parent is not None and model.records.get(parent, {}).get("kind") != "Requirement":
        raise ValueError("Parent requirement not found")
    record = dict(schemaVersion=1, id=body["id"], title=body["title"], revision=1,
        lifecycle="draft", owner=getpass.getuser(), kind="Requirement", authority="source_document",
        sourceAnchors=[anchor_id], parent=parent, verificationScope=body["scope"],
        statement=body["statement"], applicability=dict(profiles=[model.profile], condition=body["condition"]),
        requiredRelations=(deepcopy(predecessor.get("requiredRelations", []))
            if predecessor and predecessor.get("verificationScope") == body["scope"] else
            ["implemented_by", "verified_by"] if body["scope"] == "leaf" else []),
        acceptance=body["acceptance"], extensions=dict(manualDraft=dict(
            reason=body["reason"].strip(), snapshotId=model.snapshot_id,
            createdAt=datetime.now(timezone.utc).isoformat(),
            **({"requestId": request_id, "requestDigest": request_digest} if request_id else {}),
            **({"revises": {"id": predecessor["id"], "revision": predecessor["revision"],
                            "digest": loader.digest(predecessor)}} if predecessor else {}))))
    _require_new(model, record, "Requirement")
    _require_new(model, anchor, "Anchor")
    trial = copy(model)
    trial.records = dict(model.records, **{record["id"]: record, anchor_id: anchor})
    trial.resolved = model.resolved.copy()
    trial.anchor_spans = model.anchor_spans.copy()
    trial.diagnostics = []
    trial.check_anchor(anchor)
    if trial.diagnostics or anchor_id not in trial.resolved:
        raise ValueError("Source anchor could not be resolved")
    if len({item["id"] for item in record["acceptance"]}) != len(record["acceptance"]):
        raise ValueError("Duplicate acceptance IDs")
    _check_sidecar_write(model, body, record, [anchor])
    _publish(model, record, [anchor])
    return record["id"]


def write(project: Path, model: loader.Model, path: str, body: dict) -> str:
    if path == "/api/v1/reviews" and isinstance(body, dict) and "reviews" in body:
        return write_review_group(project, model, body)
    fields = {
        "/api/v1/reviews": {"targetId", "targetDigest", "decision", "reason"},
        "/api/v1/proposals": {"record"},
        "/api/v1/pattern-proposals": {"record", "reason"},
        "/api/v1/requirement-proposals": {"record", "anchors", "reason"},
    }
    optional = {"reproposalOf"} if path == "/api/v1/reviews" else set()
    if (path not in fields or not isinstance(body, dict)
            or not fields[path] | {"expectedSnapshotId", "profileId"} <= set(body)
            or set(body) - fields[path] - {"expectedSnapshotId", "profileId"} - optional):
        raise ValueError("Invalid write request")
    if not all(isinstance(v, str) and v.strip() for k, v in body.items() if k not in {"record", "anchors"}):
        raise ValueError("Expected nonempty strings")
    if (Path(project).resolve() != model.root or body["profileId"] != model.profile
            or body["expectedSnapshotId"] != model.snapshot_id):
        raise Conflict("Project, snapshot or profile changed")
    if model.fatal or any(d["ruleId"] == "ID-001" for d in model.diagnostics):
        raise ValueError("Resolve invalid sidecars or duplicate IDs before writing")
    if path == "/api/v1/reviews":
        record, anchors = _review(model, body), []
    elif path == "/api/v1/pattern-proposals":
        record, anchors = _pattern_proposal(model, body["record"], body["reason"]), []
    elif path == "/api/v1/requirement-proposals":
        record, anchors = _requirement_proposal(model, body["record"], body["anchors"], body["reason"])
    else:
        record, anchors = _proposal(model, body["record"])
    _check_sidecar_write(model, body, record, anchors)
    _publish(model, record, anchors)
    return record["id"]


class GroupEquivalenceError(ValueError):
    def __init__(self, differences):
        super().__init__("Group equivalence is unproven")
        self.differences = differences


def _group_content(model, target):
    """Compare semantic content; bind source evidence to resolved text and artifact.

    Unrecognized evidence remains identity-bound. Context-bearing fields and
    unknown extensions remain in the comparison.
    """
    identity = {"id", "revision", "lifecycle", "owner"}
    if target.get("kind") == "Requirement":
        identity.add("title")
    content = {key: value for key, value in target.items() if key not in identity}
    if target.get("kind") == "Requirement":
        def evidence(anchor_id):
            anchor = model.records.get(anchor_id, {})
            locator = anchor.get("locator", {})
            text_hash = locator.get("textHash")
            if (anchor_id in model.resolved and anchor.get("anchorKind") == "range"
                    and locator.get("type") == "range" and isinstance(text_hash, str) and text_hash):
                return {"artifact": anchor.get("artifact"), "kind": "range", "textHash": text_hash}
            return {"anchorId": anchor_id}
        content["sourceAnchors"] = [evidence(key) for key in target.get("sourceAnchors", [])]
    return content


def _group_equivalence_basis(model, target):
    """Conservative equality of review content, including references and evidence."""
    if target.get("kind") not in {"Trace", "Requirement", "VerificationPattern", "VerificationObligation", "Waiver"}:
        raise ValueError("Equivalence is unproven for this target kind; review individually")
    return loader.digest(_group_content(model, target))


def _prepare_review_group(project, model, body):
    """Validate the complete group against a single snapshot without publishing."""
    if set(body) - {"expectedSnapshotId", "profileId", "reviews", "confirmedIds", "sampleAudit", "previewDigest"} or not {"expectedSnapshotId", "profileId", "reviews", "confirmedIds"} <= set(body):
        raise ValueError("Invalid review group")
    if Path(project).resolve() != model.root or body["profileId"] != model.profile or body["expectedSnapshotId"] != model.snapshot_id:
        raise Conflict("Review group snapshot changed")
    members = body["reviews"]
    if not isinstance(members, list) or not 1 <= len(members) <= 100 or model.fatal or any(d["ruleId"] == "ID-001" for d in model.diagnostics):
        raise ValueError("Invalid review group")
    ids = [m.get("targetId") for m in members if isinstance(m, dict)]
    if (len(ids) != len(members) or any(not isinstance(key, str) or not key for key in ids)
            or len(set(ids)) != len(ids) or body["confirmedIds"] != ids):
        raise ValueError("Confirm every distinct target in order")
    kinds = {model.records.get(key, {}).get("kind") for key in ids}
    if len(kinds) != 1 or None in kinds:
        raise ValueError("Review targets must share kind")
    audit = body.get("sampleAudit")
    if audit is not None:
        if not isinstance(audit, dict) or set(audit) != {"seed", "size", "population"}:
            raise ValueError("Invalid sample audit")
        seed, size, population = audit["seed"], audit["size"], audit["population"]
        if not isinstance(seed, str) or not 1 <= len(seed) <= 128 or type(size) is not int or not isinstance(population, list) or not 1 <= size <= len(population) <= 100:
            raise ValueError("Invalid sample parameters")
        if any(not isinstance(p, dict) or set(p) != {"id", "digest"}
               or not isinstance(p["id"], str) or p["id"] not in model.records
               or not isinstance(p["digest"], str) or p["digest"] != model.target_digest(p["id"]) for p in population):
            raise ValueError("Sample population changed")
        population_ids = [p["id"] for p in population]
        if len(set(population_ids)) != len(population_ids):
            raise ValueError("Duplicate sample population")
        sampled = sorted(population_ids, key=lambda id: (hashlib.sha256((seed + "\n" + id).encode()).hexdigest(), id))[:size]
        if ids != sampled:
            raise ValueError("Only sampled targets may be approved")
    records = []
    signature = None
    differences = []
    baseline = None
    for m in members:
        if set(m) != {"targetId", "targetDigest", "decision", "reason"} or m["decision"] != "approved" or not isinstance(m["reason"], str) or not m["reason"].strip():
            raise ValueError("Invalid group approval")
        target = model.records.get(m["targetId"], {})
        current = _group_equivalence_basis(model, target) if len(members) > 1 else m["targetId"]
        if signature is None:
            signature = current
            baseline = _group_content(model, target)
        elif current != signature:
            content = _group_content(model, target)
            fields = sorted(k for k in baseline.keys() | content.keys()
                            if baseline.get(k) != content.get(k) or (k in baseline) != (k in content))
            differences.append(dict(id=m["targetId"], fields=fields))
        try:
            record = _review(model, m)
        except Conflict as exc:
            raise Conflict(f"{m['targetId']}: {exc}") from exc
        except ValueError as exc:
            raise ValueError(f"{m['targetId']}: {exc}") from exc
        if audit is not None:
            record.setdefault("extensions", {})["sampleAudit"] = audit
        _check_sidecar_write(model, dict(body, **m), record, [])
        records.append(record)
    if differences:
        raise GroupEquivalenceError(differences)
    digest = loader.digest({k: body[k] for k in ("expectedSnapshotId", "profileId", "reviews", "confirmedIds", "sampleAudit") if k in body})
    return records, digest


def preview_review_group(project, model, body):
    """Return the exact target and version set bound to the proposed decisions."""
    try:
        records, digest = _prepare_review_group(project, model, body)
    except GroupEquivalenceError as exc:
        return dict(snapshotId=model.snapshot_id, profileId=model.profile,
                    eligible=False, differences=exc.differences)
    def describe(record):
        target = model.records[record["targetId"]]
        refs = list(target.get("sourceAnchors", []))
        refs.extend(a["anchorId"] for a in target.get("anchors", []) if isinstance(a, dict) and "anchorId" in a)
        refs.extend(target[k]["id"] for k in ("from", "to") if isinstance(target.get(k), dict) and "id" in target[k])
        return dict(id=record["targetId"], digest=record["targetDigest"],
                    previousReviewId=record["previousReviewId"], reason=record["reason"],
                    title=target.get("title", ""), kind=target["kind"], references=refs)
    return dict(eligible=True, previewDigest=digest, snapshotId=model.snapshot_id, profileId=model.profile,
                targets=[describe(record) for record in records])


def write_review_group(project, model, body):
    """Publish individually validated approvals together after a matching preview."""
    records, digest = _prepare_review_group(project, model, body)
    if body.get("previewDigest") != digest:
        raise Conflict("Review group preview changed. Preview and confirm again.")
    sidecar = loader.safe_path(model.root, model.config["roots"]["sidecar"])
    if not sidecar.is_dir() or sidecar == model.root or model.ignored(sidecar):
        raise ValueError("Unsafe sidecar")
    folder = loader.safe_path(sidecar, "reviews")
    destination = loader.safe_path(folder, "group-" + uuid.uuid4().hex)
    if model.ignored(folder) or model.ignored(destination):
        raise ValueError("Ignored review destination")
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=sidecar.parent, prefix=".sael-staging-") as tmp:
        stage = Path(tmp) / "records"
        stage.mkdir()
        for record in records:
            _save(stage / (record["id"] + ".json"), record)
        stage.rename(destination)
    return [record["id"] for record in records]


def write_proposal_batch(project, model, body):
    """Validate independent drafts against one snapshot and publish them atomically."""
    if not isinstance(body, dict) or set(body) != {"expectedSnapshotId", "profileId", "records"}:
        raise ValueError("Invalid proposal batch")
    if (Path(project).resolve() != model.root or body["profileId"] != model.profile
            or body["expectedSnapshotId"] != model.snapshot_id):
        raise Conflict("Project, snapshot or profile changed")
    if model.fatal or any(d["ruleId"] == "ID-001" for d in model.diagnostics):
        raise ValueError("Resolve invalid sidecars or duplicate IDs before writing")
    records = body["records"]
    if not isinstance(records, list) or not 1 <= len(records) <= 100:
        raise ValueError("Expected 1–100 proposals")
    items, ids = [], set()
    for raw in records:
        record, anchors = _proposal(model, raw)
        for item in [record, *anchors]:
            if item["id"] in ids:
                raise ValueError("Duplicate ID in proposal batch")
            ids.add(item["id"])
            items.append(item)
    _check_sidecar_write(model, body, items[0], items[1:])
    sidecar = loader.safe_path(model.root, model.config["roots"]["sidecar"])
    if not sidecar.is_dir() or sidecar == model.root or model.ignored(sidecar):
        raise ValueError("Missing or unsafe sidecar directory")
    folder = loader.safe_path(sidecar, "traces")
    destination = loader.safe_path(folder, "batch-" + uuid.uuid4().hex)
    if model.ignored(folder) or model.ignored(destination):
        raise ValueError("Destination is ignored")
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=sidecar.parent, prefix=".sael-staging-") as tmp:
        stage = Path(tmp) / "records"
        stage.mkdir()
        for item in items:
            name = item["id"] + ".json"
            if model.ignored(loader.safe_path(destination, name)):
                raise ValueError("Member of proposal is ignored")
            _save(loader.safe_path(stage, name), item)
        stage.rename(destination)
    return [raw["id"] for raw in records]
