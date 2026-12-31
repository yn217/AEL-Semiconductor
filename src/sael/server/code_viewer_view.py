"""docs/69 6.1: snapshot-pinned, read-only source window for the shared RTL/UVM/SVA code viewer.

The Core knows the file, its content hash (version), profile and line window. It has no registered scope, analysis
level or trace anchors for a file, so those are reported as unknown instead of being guessed.
"""
KINDS = {"rtl": "RTL", "uvm": "UVM", "test": "UVM", "sva": "SVA"}
from bisect import bisect_left, bisect_right
from array import array
from threading import Lock, RLock

_lock_creation = Lock()


def _index_lock(model):
    # Concurrent viewer requests share the same immutable snapshot index.
    with _lock_creation:
        lock = getattr(model, "_code_view_index_lock", None)
        if lock is None:
            lock = model._code_view_index_lock = RLock()
        return lock


def _end_tree(rows):
    """Maximum end line per subtree of start-line-sorted anchors."""
    size = 1
    while size < len(rows):
        size *= 2
    tree = [0] * (2 * size)
    for i, row in enumerate(rows):
        tree[size + i] = row["endLine"]
    for i in range(size - 1, 0, -1):
        tree[i] = max(tree[2 * i], tree[2 * i + 1])
    return tree


def _overlapping_indices(tree, stop, first, start=0):
    """Visit only subtrees that can overlap the requested line window."""
    size = len(tree) // 2
    stack = [(1, 0, size)]
    while stack:
        node, lo, hi = stack.pop()
        if lo >= stop or hi <= start or tree[node] < first:
            continue
        if hi - lo == 1:
            yield lo
        else:
            mid = (lo + hi) // 2
            stack.append((node * 2 + 1, mid, hi))
            stack.append((node * 2, lo, mid))


def viewer_kind(artifact_kind):
    return KINDS.get(artifact_kind)


def read_view(snapshot_id, profile_id, artifact, record, source_hash, total_lines, first, lines):
    return dict(snapshotId=snapshot_id, profileId=profile_id, artifact=artifact, kind=viewer_kind(record["artifactKind"]),
                file=record["path"], version=source_hash, totalLines=total_lines, readOnly=True,
                window=dict(first=first, last=first + len(lines) - 1 if lines else first - 1), lines=list(lines),
                scope=None, level=None, anchors=None, anchorsStatus="unknown", reason="anchors_not_registered")


def _anchor_index(model, artifact):
    with _index_lock(model):
        return _build_anchor_index(model, artifact)


def _build_anchor_index(model, artifact):
    """Group once per snapshot; materialize geometry only for the viewed artifact."""
    index = getattr(model, "_code_view_anchor_index", None)
    if index is not None and artifact in index:
        return index[artifact]
    if index is None:
        index = model._code_view_anchor_index = {}
    groups = getattr(model, "_code_view_anchor_groups", None)
    if groups is None:
        groups = {}
        for anchor in model.by_kind["Anchor"]:
            aid, art = anchor["id"], anchor["artifact"]
            if aid not in model.resolved or art in model.stale or art not in model.sources:
                continue
            source = model.sources[art]
            if (anchor["snapshot"]["contentHash"] in (source.hash, source.lf_hash)
                    and model.anchor_spans.get(aid)):
                groups.setdefault(art, []).append(anchor)
        roles = {}
        for trace in model.by_kind["Trace"]:
            if model.profile not in trace.get("scope", []):
                continue
            for ref in trace.get("anchors", []):
                roles.setdefault(ref["anchorId"], []).append((trace["id"], ref.get("role"),
                    trace.get("lifecycle") if trace["id"] in model.valid_traces else "candidate"))
        model._code_view_anchor_groups = groups
        model._code_view_anchor_roles = roles
    if artifact not in index and artifact in groups:
        rows = []
        source = model.sources[artifact]
        for anchor in groups[artifact]:
            aid = anchor["id"]
            span = model.anchor_spans.get(aid)
            refs = model._code_view_anchor_roles.get(aid, [])
            rows.append(dict(id=aid, span=span, startLine=span["startLine"],
                endLine=span["endLine"] - (span["endColumn"] == 1 and span["endLine"] > span["startLine"]),
                state="approved" if any(r[2] == "approved" for r in refs) else "candidate" if refs else "unknown",
                role=", ".join(sorted({r[1] for r in refs if isinstance(r[1], str)})) or None,
                traceIds=sorted({r[0] for r in refs}), version=source.hash))
        rows.sort(key=lambda a: (a["startLine"], a["span"]["startColumn"], a["id"]))
        starts = [a["startLine"] for a in rows]
        index[artifact] = rows, starts, _end_tree(rows)
    return index.get(artifact, ([], [], []))


def anchor_window(model, artifact, source_hash, first, last):
    rows, starts, tree = _anchor_index(model, artifact)
    stop = bisect_right(starts, last)
    return [rows[i] for i in _overlapping_indices(tree, stop, first)
            if rows[i]["version"] == source_hash]


def anchor_window_page(model, artifact, source_hash, first, last, cursor=0, limit=256):
    """Bound dense anchor windows without scanning earlier pages again."""
    if type(cursor) is not int or cursor < 0 or type(limit) is not int or not 1 <= limit <= 256:
        raise ValueError("Invalid anchor page")
    rows, starts, tree = _anchor_index(model, artifact)
    if cursor > len(rows):
        raise ValueError("Invalid anchor cursor")
    stop = bisect_right(starts, last)
    items = []
    for i in _overlapping_indices(tree, stop, first, cursor):
        if rows[i]["version"] != source_hash:
            continue
        if len(items) == limit:
            return items, i
        items.append(rows[i])
    return items, None


def _point_index(model, artifact, rows):
    # Only one request builds a potentially large point index per snapshot.
    with _index_lock(model):
        return _build_point_index(model, artifact, rows)


def _build_point_index(model, artifact, rows):
    indexes = getattr(model, "_code_view_point_indexes", None)
    if indexes is None:
        indexes = model._code_view_point_indexes = {}
    index = indexes.get(artifact)
    if index is None:
        size = 1
        while size < len(rows):
            size *= 2
        # Most source coordinates fit in 32 bits. Store the lexicographic
        # coordinates in compact arrays for dense generated RTL. Retain exact
        # tuple coordinates for unusually large source positions.
        bound = (1 << 32) - 1
        compact = all(all(0 <= r["span"][k] <= bound for k in
                          ("startLine", "startColumn", "endLine", "endColumn")) for r in rows)
        if compact:
            starts = array('Q', ((r["span"]["startLine"] << 32) | r["span"]["startColumn"] for r in rows))
            tree = array('Q', [0]) * (2 * size)
            for i, row in enumerate(rows):
                span = row["span"]
                tree[size + i] = (span["endLine"] << 32) | span["endColumn"]
        else:
            starts = [(r["span"]["startLine"], r["span"]["startColumn"]) for r in rows]
            tree = [(0, 0)] * (2 * size)
            for i, row in enumerate(rows):
                span = row["span"]
                tree[size + i] = (span["endLine"], span["endColumn"])
        for i in range(size - 1, 0, -1):
            tree[i] = max(tree[2 * i], tree[2 * i + 1])
        index = indexes[artifact] = starts, tree, compact
    return index


def anchor_point_page(model, artifact, source_hash, line, column, cursor=0, limit=256):
    """Page anchors containing one position using a lazy snapshot-bound index."""
    if (type(line) is not int or line < 1 or type(column) is not int or column < 1
            or type(cursor) is not int or cursor < 0 or type(limit) is not int or not 1 <= limit <= 256):
        raise ValueError("Invalid anchor point page")
    rows, _, _ = _anchor_index(model, artifact)
    starts, tree, compact = _point_index(model, artifact, rows)
    if cursor > len(rows):
        raise ValueError("Invalid anchor cursor")
    point = (line, column)
    start_key = ((line << 32) | min(column, (1 << 32) - 1)) if compact else point
    end_key = start_key + 1 if compact else (line, column + 1)
    items = []
    for i in _overlapping_indices(tree, bisect_right(starts, start_key), end_key, cursor):
        row = rows[i]
        span = row["span"]
        if row["version"] != source_hash or (span["endLine"], span["endColumn"]) <= point:
            continue
        if len(items) == limit:
            return items, i
        items.append(row)
    return items, None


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
