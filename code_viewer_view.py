"""docs/69 6.1: snapshot-pinned, read-only source window for the shared RTL/UVM/SVA code viewer.

The Core knows the file, its content hash (version), profile and line window. It has no registered scope, analysis
level or trace anchors for a file, so those are reported as unknown instead of being guessed.
"""
KINDS = {"rtl": "RTL", "uvm": "UVM", "test": "UVM", "sva": "SVA"}


def viewer_kind(artifact_kind):
    return KINDS.get(artifact_kind)


def read_view(snapshot_id, profile_id, artifact, record, source_hash, total_lines, first, lines):
    return dict(snapshotId=snapshot_id, profileId=profile_id, artifact=artifact, kind=viewer_kind(record["artifactKind"]),
                file=record["path"], version=source_hash, totalLines=total_lines, readOnly=True,
                window=dict(first=first, last=first + len(lines) - 1 if lines else first - 1), lines=list(lines),
                scope=None, level=None, anchors=None, anchorsStatus="unknown", reason="anchors_not_registered")
