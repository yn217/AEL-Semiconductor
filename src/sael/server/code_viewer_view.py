"""docs/69 6.1: snapshot-pinned, read-only source window for the shared RTL/UVM/SVA code viewer.

The Core knows the file, its content hash (version), profile and line window. It has no registered scope, analysis
level or trace anchors for a file, so those are reported as unknown instead of being guessed.
"""
KINDS = {"rtl": "RTL", "uvm": "UVM", "test": "UVM", "sva": "SVA"}
from bisect import bisect_left, bisect_right


def viewer_kind(artifact_kind):
    return KINDS.get(artifact_kind)


def read_view(snapshot_id, profile_id, artifact, record, source_hash, total_lines, first, lines):
    return dict(snapshotId=snapshot_id, profileId=profile_id, artifact=artifact, kind=viewer_kind(record["artifactKind"]),
                file=record["path"], version=source_hash, totalLines=total_lines, readOnly=True,
                window=dict(first=first, last=first + len(lines) - 1 if lines else first - 1), lines=list(lines),
                scope=None, level=None, anchors=None, anchorsStatus="unknown", reason="anchors_not_registered")


def _anchor_index(model, artifact):
    """Index validated, current anchors once per immutable snapshot."""
    index = getattr(model, "_code_view_anchor_index", None)
    if index is None:
        roles = {}
        for trace in model.by_kind["Trace"]:
            if model.profile not in trace.get("scope", []):
                continue
            for ref in trace.get("anchors", []):
                roles.setdefault(ref["anchorId"], []).append((trace["id"], ref.get("role"),
                    trace.get("lifecycle") if trace["id"] in model.valid_traces else "candidate"))
        groups = {}
        for anchor in model.by_kind["Anchor"]:
            aid, art = anchor["id"], anchor["artifact"]
            if aid not in model.resolved or art in model.stale or art not in model.sources:
                continue
            source = model.sources[art]
            if anchor["snapshot"]["contentHash"] not in (source.hash, source.lf_hash):
                continue
            span = model.anchor_spans.get(aid)
            if not span:
                continue
            refs = roles.get(aid, [])
            groups.setdefault(art, []).append(dict(id=aid, span=span, startLine=span["startLine"],
                endLine=span["endLine"] - (span["endColumn"] == 1 and span["endLine"] > span["startLine"]),
                state="approved" if any(r[2] == "approved" for r in refs) else "candidate" if refs else "unknown",
                role=", ".join(sorted({r[1] for r in refs if isinstance(r[1], str)})) or None,
                traceIds=sorted({r[0] for r in refs}), version=source.hash))
        index = {}
        for art, rows in groups.items():
            rows.sort(key=lambda a: (a["startLine"], a["span"]["startColumn"], a["id"]))
            starts, max_ends, high = [], [], 0
            for a in rows:
                starts.append(a["startLine"])
                high = max(high, a["endLine"])
                max_ends.append(high)
            index[art] = rows, starts, max_ends
        model._code_view_anchor_index = index
    return index.get(artifact, ([], [], []))


def anchor_window(model, artifact, source_hash, first, last):
    rows, starts, ends = _anchor_index(model, artifact)
    lo, hi = bisect_left(ends, first), bisect_right(starts, last)
    return [a for a in rows[lo:hi] if a["version"] == source_hash and a["endLine"] >= first]


def anchor_neighbors(model, artifact, source_hash, first, last):
    """Nearest current anchors outside a window, for cross-page navigation."""
    rows, starts, _ = _anchor_index(model, artifact)
    before, after = bisect_left(starts, first) - 1, bisect_right(starts, last)
    def find(i, step):
        while 0 <= i < len(rows):
            row = rows[i]
            if row["version"] == source_hash:
                return dict(id=row["id"], line=row["startLine"], column=row["span"]["startColumn"])
            i += step
        return None
    return dict(before=find(before, -1), after=find(after, 1))
