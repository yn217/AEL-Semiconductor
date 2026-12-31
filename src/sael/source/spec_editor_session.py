"""Draft session over a read-only original (docs/67 6.2-6.3). Candidates are built in memory only."""
import hashlib

import spec_editor_model as model


class WriteRejected(Exception):
    """The original is read-only in the MVP; only drafts and sidecar candidates may be created."""


class DraftRejected(Exception):
    def __init__(self, diagnostics):
        super().__init__("; ".join(d["code"] for d in diagnostics))
        self.diagnostics = diagnostics


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_original(path, data):
    raise WriteRejected(f"original is read-only: {path}")


def apply_operations(source, operations):
    """Return candidate bytes. source is never mutated. Byte ranges are end-exclusive."""
    diags = []
    for i, op in enumerate(operations):
        diags += model.check_operation(op, f"operations[{i}]")
    diags += model.check_overlaps(operations)
    if diags:
        raise DraftRejected(diags)
    try:
        source.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DraftRejected([dict(code="source_encoding", path="source", message="UTF-8 source required")]) from exc
    edits = []
    for i, op in enumerate(operations):
        kind, rng = op["kind"], op.get("range")
        if kind == "sidecar_update":
            raise DraftRejected([dict(code="sidecar_not_source_edit", path=f"operations[{i}].kind",
                                      message="sidecar updates cannot be applied to source bytes")])
        if rng is None:
            raise DraftRejected([{"code": "range_required", "path": f"operations[{i}].range",
                                  "message": f"{kind} needs range to locate the span"}])
        if rng["end"] > len(source):
            raise DraftRejected([{"code": "range_out_of_bounds", "path": f"operations[{i}].range",
                                  "message": "range exceeds source"}])
        if any(pos < len(source) and source[pos] & 0xC0 == 0x80 for pos in (rng["start"], rng["end"])):
            raise DraftRejected([dict(code="utf8_boundary", path=f"operations[{i}].range",
                                      message="range splits a UTF-8 character")])
        if digest(source[rng["start"]:rng["end"]]) != op["expectedOldDigest"]:
            raise DraftRejected([{"code": "old_digest_mismatch", "path": f"operations[{i}].expectedOldDigest",
                                  "message": "span differs from the digest the draft was based on"}])
        try:
            rep = op.get("replacement", "").encode("utf-8") if kind != "delete_span" else b""
        except UnicodeEncodeError as exc:
            raise DraftRejected([dict(code="replacement_encoding", path=f"operations[{i}].replacement",
                                      message="replacement must be valid UTF-8")]) from exc
        if kind == "insert_before":
            edits.append((rng["start"], rng["start"], rep))
        elif kind == "insert_after":
            edits.append((rng["end"], rng["end"], rep))
        else:
            edits.append((rng["start"], rng["end"], rep))
    # Assemble once so a large batch does not shift the remaining source for every edit.
    # Equal insertion points follow the same order as the former reverse slice writes.
    parts, cursor = [], 0
    for _, (start, end, replacement) in sorted(enumerate(edits), key=lambda item: (item[1][0], item[1][1], -item[0])):
        parts.extend((source[cursor:start], replacement))
        cursor = end
    parts.append(source[cursor:])
    return b"".join(parts)
