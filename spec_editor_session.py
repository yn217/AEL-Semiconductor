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
    edits = []
    for i, op in enumerate(operations):
        kind, rng = op["kind"], op.get("range")
        if kind == "sidecar_update":
            continue
        if rng is None:
            raise DraftRejected([{"code": "range_required", "path": f"operations[{i}].range",
                                  "message": f"{kind} needs range to locate the span"}])
        if rng["end"] > len(source):
            raise DraftRejected([{"code": "range_out_of_bounds", "path": f"operations[{i}].range",
                                  "message": "range exceeds source"}])
        if digest(source[rng["start"]:rng["end"]]) != op["expectedOldDigest"]:
            raise DraftRejected([{"code": "old_digest_mismatch", "path": f"operations[{i}].expectedOldDigest",
                                  "message": "span differs from the digest the draft was based on"}])
        rep = op.get("replacement", "").encode("utf-8") if kind != "delete_span" else b""
        if kind == "insert_before":
            edits.append((rng["start"], rng["start"], rep))
        elif kind == "insert_after":
            edits.append((rng["end"], rng["end"], rep))
        else:
            edits.append((rng["start"], rng["end"], rep))
    out = bytearray(source)
    for s, e, rep in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
        out[s:e] = rep
    return bytes(out)
