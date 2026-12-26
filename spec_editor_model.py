"""Spec editor draft data contract (docs/67 6.2). Pure validation; no source or record edits."""
import re

KINDS = frozenset({"replace_span", "insert_before", "insert_after", "delete_span", "sidecar_update"})
STATUSES = frozenset({"read_only", "editing", "dirty", "validating", "review_ready",
                      "submitted", "conflict", "discarded"})
DRAFT_FIELDS = ("draftId", "artifactId", "baseSnapshotId", "baseDigest", "revision",
                "operations", "diagnostics", "status")
OP_FIELDS = ("id", "kind", "targetAnchorRef", "expectedOldDigest", "affectedEntityRefs")
OP_OPTIONAL = ("range", "replacement")
DRAFT_PREFIX = "draft:"
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _diag(code, path, message):
    return {"code": code, "path": path, "message": message}


def is_draft_id(value):
    return isinstance(value, str) and value.startswith(DRAFT_PREFIX) and len(value) > len(DRAFT_PREFIX)


def is_approved_id(value):
    return isinstance(value, str) and bool(value) and not value.startswith(DRAFT_PREFIX)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def check_range(rng, path):
    """Byte range [start, end): end exclusive."""
    if not isinstance(rng, dict) or set(rng) != {"start", "end"}:
        return [_diag("range_shape", path, "range must be {start,end}")]
    s, e = rng["start"], rng["end"]
    if not (_is_int(s) and _is_int(e)) or s < 0:
        return [_diag("range_value", path, "start/end must be integers, start >= 0")]
    if e < s:
        return [_diag("range_order", path, "end (exclusive) must not precede start")]
    return []


def check_operation(op, path="operation"):
    if not isinstance(op, dict):
        return [_diag("operation_shape", path, "operation must be an object")]
    out = [_diag("missing_field", f"{path}.{f}", "required field missing") for f in OP_FIELDS if f not in op]
    out += [_diag("unknown_field", f"{path}.{f}", "field not in contract")
            for f in set(op) - set(OP_FIELDS) - set(OP_OPTIONAL)]
    if out:
        return out
    if not is_draft_id(op["id"]):
        out.append(_diag("operation_id_namespace", f"{path}.id", f"operation id must start with {DRAFT_PREFIX}"))
    if not isinstance(op["kind"], str) or op["kind"] not in KINDS:
        out.append(_diag("unknown_kind", f"{path}.kind", "kind not defined"))
        return out
    if not isinstance(op["targetAnchorRef"], str) or not op["targetAnchorRef"]:
        out.append(_diag("target_anchor", f"{path}.targetAnchorRef", "non-empty anchor ref required"))
    if not isinstance(op["expectedOldDigest"], str) or not _DIGEST.match(op["expectedOldDigest"]):
        out.append(_diag("old_digest", f"{path}.expectedOldDigest", "sha256 hex required"))
    refs = op["affectedEntityRefs"]
    if not isinstance(refs, list) or not all(isinstance(r, str) and r for r in refs):
        out.append(_diag("affected_refs", f"{path}.affectedEntityRefs", "list of non-empty strings required"))
    kind = op["kind"]
    if "range" in op:
        range_diags = check_range(op["range"], f"{path}.range")
        out += range_diags
        if not range_diags and kind in ("replace_span", "delete_span") and op["range"]["start"] == op["range"]["end"]:
            out.append(_diag("range_empty", f"{path}.range", f"{kind} needs a non-empty range"))
    elif kind in ("replace_span", "delete_span"):
        out.append(_diag("range_required", f"{path}.range", f"{kind} needs range"))
    if kind in ("replace_span", "insert_before", "insert_after") and not isinstance(op.get("replacement"), str):
        out.append(_diag("replacement_required", f"{path}.replacement", f"{kind} needs string replacement"))
    if kind == "delete_span" and "replacement" in op:
        out.append(_diag("replacement_forbidden", f"{path}.replacement", "delete_span takes no replacement"))
    return out


def check_overlaps(operations):
    """Reject bulk edits whose byte ranges overlap. Adjacent ranges (end == start) are allowed."""
    spans = sorted((op["range"]["start"], op["range"]["end"], i) for i, op in enumerate(operations)
                   if isinstance(op, dict) and isinstance(op.get("range"), dict)
                   and not check_range(op["range"], ""))
    out = []
    reach_end, reach_idx = None, None
    insert_points = set()
    for s, e, i in spans:
        if s == e:
            if s in insert_points:
                out.append(_diag("range_overlap", f"operations[{i}].range", "duplicate insertion point"))
            insert_points.add(s)
        if reach_end is not None and s < reach_end:
            out.append(_diag("range_overlap", f"operations[{i}].range", f"overlaps operations[{reach_idx}]"))
        if reach_end is None or e > reach_end:
            reach_end, reach_idx = e, i
    return out


def check_draft(draft):
    """Return diagnostics; an empty list means the draft shape is valid. Never raises on bad input."""
    if not isinstance(draft, dict):
        return [_diag("draft_shape", "draft", "draft must be an object")]
    out = [_diag("missing_field", f"draft.{f}", "required field missing") for f in DRAFT_FIELDS if f not in draft]
    out += [_diag("unknown_field", f"draft.{f}", "field not in contract") for f in set(draft) - set(DRAFT_FIELDS)]
    if out:
        return out
    if not is_draft_id(draft["draftId"]):
        out.append(_diag("draft_id_namespace", "draft.draftId", f"draftId must start with {DRAFT_PREFIX}"))
    for f in ("artifactId", "baseSnapshotId"):
        if not is_approved_id(draft[f]):
            out.append(_diag("approved_id", f"draft.{f}", "approved (non-draft) id required"))
    if not isinstance(draft["baseDigest"], str) or not _DIGEST.match(draft["baseDigest"]):
        out.append(_diag("base_digest", "draft.baseDigest", "sha256 hex required"))
    if not _is_int(draft["revision"]) or draft["revision"] < 0:
        out.append(_diag("revision", "draft.revision", "non-negative integer required"))
    if not isinstance(draft["status"], str) or draft["status"] not in STATUSES:
        out.append(_diag("unknown_status", "draft.status", "status not defined"))
    if not isinstance(draft["diagnostics"], list):
        out.append(_diag("diagnostics_shape", "draft.diagnostics", "list required"))
    ops = draft["operations"]
    if not isinstance(ops, list):
        return out + [_diag("operations_shape", "draft.operations", "list required")]
    ids = set()
    for i, op in enumerate(ops):
        out += check_operation(op, f"operations[{i}]")
        oid = op.get("id") if isinstance(op, dict) else None
        if isinstance(oid, str) and oid in ids:
            out.append(_diag("duplicate_operation_id", f"operations[{i}].id", "duplicate id"))
        if isinstance(oid, str):
            ids.add(oid)
    out += check_overlaps(ops)
    return out


def check_base_version(draft, current_snapshot_id, current_digest):
    """Compare the draft base with the current version. match / conflict / unknown; never guesses.

    Missing or malformed current values are unknown, not match. profile is not part of
    the EditorDraft contract, so it is not compared here.
    """
    if check_draft(draft):
        return {"state": "unknown", "reasons": ["draft_unusable"]}
    if not is_approved_id(current_snapshot_id) or not (isinstance(current_digest, str) and _DIGEST.match(current_digest)):
        return {"state": "unknown", "reasons": ["current_version_unavailable"]}
    reasons = []
    if draft["baseSnapshotId"] != current_snapshot_id:
        reasons.append("snapshot_mismatch")
    if draft["baseDigest"] != current_digest:
        reasons.append("digest_mismatch")
    return {"state": "conflict", "reasons": reasons} if reasons else {"state": "match", "reasons": []}


def resolve_row_move(old_rows, new_rows):
    """Re-resolve anchors after a table row move by exact row digest.

    old rows: {"anchorId","digest"}; new rows: {"digest"}. A new row keeps an
    existing anchor ID only when its digest matches exactly one old row and is
    itself unique. Duplicates need manual review; no match is unknown. Nothing is guessed.
    """
    old_by = {}
    for r in old_rows:
        old_by.setdefault(r["digest"], []).append(r["anchorId"])
    new_count = {}
    for r in new_rows:
        new_count[r["digest"]] = new_count.get(r["digest"], 0) + 1
    result = []
    for i, r in enumerate(new_rows):
        cands = old_by.get(r["digest"], [])
        if len(cands) == 1 and new_count[r["digest"]] == 1:
            result.append({"index": i, "state": "resolved", "anchorId": cands[0]})
        elif not cands:
            result.append({"index": i, "state": "unknown", "anchorId": None})
        else:
            result.append({"index": i, "state": "manual_review", "anchorId": None, "candidates": list(cands)})
    return result
