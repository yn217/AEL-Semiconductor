"""Snapshot-local, requirement-centered windows for large workbenches."""
from bisect import bisect_left, bisect_right
from array import array
import sys
from collections import defaultdict, OrderedDict
from concurrent.futures import Future
from heapq import merge
from threading import Lock, Thread, BoundedSemaphore
from interval_index import IntervalIndex
from matrix_index import MatrixIndex, MatrixSearches, check_cancel
from source_index import IndexCancelled
from wire_cache import WireCache

WINDOW = 32
DIRECT_SELECTION_LIMIT = 16_384
EAGER_LIMIT = 512
SUBTREE_WINDOW_LIMIT = 256
IMPLEMENTATION_WINDOW_LIMIT = 1024
IMPLEMENTATION_REF_WINDOW_LIMIT = 4096
PATTERN_WINDOW_LIMIT = 100
PATTERN_PAGE = 20
PATTERN_LINK_DEFER = 1024
TRACE_WIRE_LIMIT = 1024
TRACE_WINDOW_REF_BUDGET = 4096
VERIFIED_WINDOW_LIMIT = 100
PATTERN_OWNER_LIMIT = 1024
IMPACT_PAGE = 100
DOCK_CHECKPOINT_STRIDE = 4096
LAZY_ANCHOR_LIMIT = 20_000
REASON_INDEX_LIMIT = 200_000
_SELECTION_BUILD_SLOTS = BoundedSemaphore(2)


class SelectionBuildError(RuntimeError):
    pass


def pack_display_spans(anchors):
    """Wire format for paint-only ranges. Navigation still uses full anchor records."""
    result = []
    for anchor in anchors:
        span = anchor["snapshot"]["span"]
        result.extend((span["startLine"], span["startColumn"], span["endLine"], span["endColumn"]))
    return {"format": "span4", "spans": result}


def trace_for_window(trace):
    """Keep large verification edges navigable without transferring every range."""
    if trace["relation"] == "verified_by" and len(trace["anchors"]) > TRACE_WIRE_LIMIT:
        return dict(trace, anchors=[], deferredAnchorCount=len(trace["anchors"]))
    return trace


def pack_display_spans_binary(anchors):
    """Little-endian IEEE-754 coordinates, four float64 values per span."""
    result = array("d")
    for anchor in anchors:
        span = anchor["snapshot"]["span"]
        result.extend((span["startLine"], span["startColumn"], span["endLine"], span["endColumn"]))
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


def pack_paint_ranges_binary(ranges):
    """Encode internal paint tuples without constructing anchor dictionaries."""
    result = array("d")
    for item in ranges:
        result.extend(item[:4])
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


class BrowseIndex:
    def __init__(self, rows, *, cancel_event=None, force_lazy_anchors=False):
        self.wire_cache = WireCache()
        def checkpoint(position=0):
            if position % 128 == 0 and cancel_event is not None and cancel_event.is_set():
                raise IndexCancelled("browse indexing canceled")
        self.catalog = []
        self.links = defaultdict(list)
        self.impact_links = defaultdict(list)
        self.implementation_review_links = defaultdict(list)
        self.non_implementation_links = defaultdict(list)
        self.verified_links = defaultdict(list)
        self.pattern_review_links = defaultdict(list)
        self.linked_patterns = defaultdict(set)
        self.implementation_counts = defaultdict(int)
        self.implementation_ref_counts = defaultdict(int)
        self.parents = defaultdict(list)
        self.by_anchor = defaultdict(set)
        self.traces_by_anchor = defaultdict(list)
        self.review_trace_ids = []
        self.review_ids_by_state = defaultdict(list)
        self.implementation_review_ids = []
        self.implementation_review_ids_by_state = defaultdict(list)
        self.review_search_text = None
        self.review_text_build = None
        self.review_search_cache = OrderedDict()
        self.review_search_builds = {}
        self.review_search_lock = Lock()
        self.review_search_weight = 0
        self.by_pattern = defaultdict(set)
        self.patterns = {}
        self.patterns_by_requirement = defaultdict(set)
        self.pattern_id_cache = OrderedDict()
        self.pattern_id_lock = Lock()
        self.pattern_id_weight = 0
        self.pattern_catalog_cache = OrderedDict()
        self.pattern_catalog_builds = {}
        self.pattern_catalog_lock = Lock()
        self.pattern_catalog_weight = 0
        self.pattern_owner_cache = OrderedDict()
        self.pattern_owner_weight = 0
        self.pattern_owner_builds = {}
        self.pattern_field_indexes = OrderedDict()
        self.pattern_field_builds = {}
        self.pattern_field_weight = 0
        self.pattern_field_summaries = OrderedDict()
        self.pattern_summary_builds = {}
        self.pattern_field_cursors = OrderedDict()
        self.pattern_field_lock = Lock()
        self.trace_orders = OrderedDict()
        self.trace_order_lock = Lock()
        self.trace_order_weight = 0
        self.history = defaultdict(list)
        self.matrix_index = None
        self.matrix_lock = Lock()
        self.matrix_searches = MatrixSearches()
        self.reverse_cache = OrderedDict()
        self.reverse_pages = OrderedDict()
        self.reverse_builds = {}
        self.reverse_page_builds = {}
        self.reverse_promotions = {}
        self.reverse_lock = Lock()
        self.selection_indexes = OrderedDict()
        self.selection_builds = {}
        self.selection_lock = Lock()
        self.selection_weight = 0
        self.selection_matches = OrderedDict()
        self.selection_match_weight = 0
        self.selection_jobs = {}
        self.impact_cache = OrderedDict()
        # Dock counts are reused by every review-state page. Keep the base
        # index separate from searches and unrelated verification queries.
        self.dock_count_cache = OrderedDict()
        self.dock_search_cache = OrderedDict()
        self.dock_cursors = OrderedDict()
        self.verification_cache = OrderedDict()
        self.trace_edge_cache = OrderedDict()
        self.source_paint_cache = OrderedDict()
        self.source_files_cache = OrderedDict()
        self.source_locations_cache = OrderedDict()
        self.impact_builds = {}
        self.reason_pages = OrderedDict()
        self.reason_builds = {}
        self.reason_indexes = OrderedDict()
        self.reason_index_builds = {}
        self.reason_index_weight = 0
        self.reason_cursors = OrderedDict()
        self.impact_lock = Lock()
        ids = []
        self.anchors = {}
        self.records = {}
        for position, row in enumerate(rows):
            checkpoint(position)
            self.records[row["id"]] = row
            kind, key = row["kind"], row["id"]
            if kind == "Trace":
                self.review_trace_ids.append(key)
                listed_state = row["reviewState"]
                self.review_ids_by_state[listed_state].append(key)
                src = row["from"]["id"]
                for anchor_id in {ref["anchorId"] for ref in row["anchors"]}:
                    self.traces_by_anchor[anchor_id].append(key)
                self.links[src].append(row)
                if row["relation"] == "implemented_by":
                    self.implementation_review_ids.append(key)
                    self.implementation_review_ids_by_state[listed_state].append(key)
                    self.implementation_review_links[src].append(row)
                if (row["relation"] in ("implemented_by", "allocated_to")
                        and row["reviewState"] != "rejected"
                        and (row["reviewState"] != "stale" or row["relation"] == "implemented_by")):
                    self.impact_links[src].append(row)
                if row["relation"] == "implemented_by" and row["reviewState"] != "rejected":
                    self.implementation_counts[src] += 1
                    self.implementation_ref_counts[src] += len(row["anchors"])
                if row["relation"] != "implemented_by":
                    self.non_implementation_links[src].append(row)
                if row["relation"] == "verified_by" and row["reviewState"] not in ("rejected", "stale"):
                    self.verified_links[src].append(row)
                if row["reviewState"] not in ("rejected", "stale"):
                    for a in row["anchors"]:
                        self.by_anchor[a["anchorId"]].add(src)
                    if row["relation"] == "verified_by":
                        self.by_pattern[row["to"]["id"]].add(src)
            elif kind == "VerificationPattern":
                self.patterns[key] = row
                for requirement_id in row.get("requirements", []):
                    self.patterns_by_requirement[requirement_id].add(key)
                self.catalog.append({name: row[name] for name in
                                     ("id", "kind", "title", "profiles", "lifecycle")})
            elif kind == "Requirement":
                ids.append(key)
                if row.get("parent"):
                    self.parents[row["parent"]].append(key)
                for aid in row["sourceAnchors"]:
                    self.by_anchor[aid].add(key)
            elif kind == "Component":
                item = {name: row[name] for name in ("id", "kind", "title", "parent", "profiles") if name in row}
                semiconductor = row.get("extensions", {}).get("semiconductor", {})
                item["extensions"] = {"semiconductor": {
                    name: semiconductor[name] for name in ("rtlArtifactId", "rtlModule")
                    if name in semiconductor
                }}
                self.catalog.append(item)
            elif kind == "Anchor":
                self.anchors[key] = row
            elif kind == "Artifact":
                item = {name:row[name] for name in
                        ("id","kind","artifactKind","path","profiles","title","hash","lines") if name in row}
                if row.get("documentSource"):
                    item["documentSource"] = {k: row["documentSource"][k] for k in ("path", "format", "hash")}
                self.catalog.append(item)
            elif kind == "Review":
                self.history[row["targetId"]].append(row)
        # Reverse lookups distinguish direct requirement owners from pattern
        # owners once, instead of checking the kind of every edge per click.
        for position, (owner, links) in enumerate(self.non_implementation_links.items()):
            checkpoint(position)
            for link in links:
                if (owner in self.patterns and link["relation"] in ("observed_by", "realized_by")
                        and link["reviewState"] not in ("rejected", "stale")):
                    self.pattern_review_links[owner].append(link)
                if link["to"]["id"] in self.patterns:
                    self.linked_patterns[owner].add(link["to"]["id"])
        for position, (anchor, owners) in enumerate(self.by_anchor.items()):
            checkpoint(position)
            direct, expandable = set(), set()
            for owner in owners:
                if self.records.get(owner, {}).get("kind") == "Requirement":
                    direct.add(owner)
                else:
                    expandable.add(owner)
            self.by_anchor[anchor] = direct, expandable
        self.ids = sorted(ids)
        self.review_trace_ids.sort()
        self.implementation_review_ids.sort()
        for trace_ids in self.implementation_review_ids_by_state.values():
            trace_ids.sort()
        for trace_ids in self.review_ids_by_state.values():
            trace_ids.sort()
        for trace_ids in self.traces_by_anchor.values():
            trace_ids.sort()
        self.invalid_anchors = any(not anchor["valid"] for anchor in self.anchors.values())
        self.lazy_anchors = force_lazy_anchors or len(self.anchors) > LAZY_ANCHOR_LIMIT
        self.anchor_indexes = {}
        self.small_anchors_by_artifact = defaultdict(list)
        self.small_line_ranges = {}
        self.small_page_indexes = {}
        if not self.lazy_anchors:
            # Decide after counting. Large projects never allocate a second
            # catalog entry per anchor just to discard it before publication.
            for position, anchor in enumerate(self.anchors.values()):
                checkpoint(position)
                if anchor["valid"]:
                    self.small_anchors_by_artifact[anchor["artifact"]].append(anchor)
                self.catalog.append(dict(id=anchor["id"], kind="Anchor", valid=anchor["valid"],
                                         artifact=anchor["artifact"],
                                         snapshot={"span": anchor["snapshot"]["span"]}))
            for artifact, anchors in self.small_anchors_by_artifact.items():
                intervals = []
                for anchor in anchors:
                    span = anchor["snapshot"]["span"]
                    last = span["endLine"] - int(span["endLine"] > span["startLine"] and span["endColumn"] == 1)
                    intervals.append((span["startLine"], last))
                merged = []
                for first, last in sorted(intervals):
                    if merged and first <= merged[-1][1] + 1:
                        merged[-1][1] = max(merged[-1][1], last)
                    else:
                        merged.append([first, last])
                self.small_line_ranges[artifact] = ([a for a, _ in merged], [b for _, b in merged])
        if self.lazy_anchors:
            by_artifact = defaultdict(list)
            for anchor in self.anchors.values():
                if anchor["valid"]:
                    by_artifact[anchor["artifact"]].append(anchor)
            for artifact, anchors in by_artifact.items():
                checkpoint()
                anchors.sort(key=lambda a: (a["snapshot"]["span"]["startLine"],
                                            a["snapshot"]["span"]["endLine"], a["id"]))
                checkpoint()
                starts, ends, lines = [], [], []
                for position, anchor in enumerate(anchors):
                    checkpoint(position)
                    span = anchor["snapshot"]["span"]
                    starts.append(span["startLine"])
                    # End coordinates are exclusive. A span ending at column
                    # one does not cover text on that final line.
                    last_line = span["endLine"] - int(span["endLine"] > span["startLine"] and span["endColumn"] == 1)
                    ends.append(last_line)
                    if lines and span["startLine"] <= lines[-1][1] + 1:
                        lines[-1][1] = max(lines[-1][1], last_line)
                    else:
                        lines.append([span["startLine"], last_line])
                base = 1 << (len(anchors) - 1).bit_length()
                minimum = array("q", [2**63 - 1]) * (base * 2)
                maximum = array("q", [0]) * (base * 2)
                for i, end in enumerate(ends):
                    checkpoint(i)
                    minimum[base + i] = maximum[base + i] = end
                for i in range(base - 1, 0, -1):
                    checkpoint(i)
                    minimum[i] = min(minimum[i * 2], minimum[i * 2 + 1])
                    maximum[i] = max(maximum[i * 2], maximum[i * 2 + 1])
                self.anchor_indexes[artifact] = (anchors, starts, sorted(ends), (base, minimum, maximum),
                                                 [a for a, _ in lines], [b for _, b in lines])
        # Keep the requirement portion of the initial catalog in ID order.
        # The browser can use it directly without sorting a very large array.
        for position, key in enumerate(self.ids):
            checkpoint(position)
            row = self.records[key]
            item = {name: row[name] for name in
                    ("id", "kind", "title", "parent") if name in row}
            # A resolved source location lets the viewer start reading the
            # selected specification while the full relationship window loads.
            for anchor_id in row["sourceAnchors"]:
                anchor = self.anchors.get(anchor_id)
                if anchor and anchor["valid"]:
                    item["sourcePreview"] = {name: anchor[name] for name in
                                             ("id", "valid", "artifact", "snapshot")}
                    break
            self.catalog.append(item)
        checkpoint()

    def mapped_lines(self, artifact, first, last):
        if not 1 <= first <= last or last - first >= 192:
            raise ValueError("Invalid source window")
        index = self.anchor_indexes.get(artifact)
        if not index:
            starts, ends = self.small_line_ranges.get(artifact, ((), ()))
        else:
            _, _, _, _, starts, ends = index
        pos = bisect_left(ends, first)
        result = []
        while pos < len(starts) and starts[pos] <= last:
            result.extend(range(max(first, starts[pos]), min(last, ends[pos]) + 1))
            pos += 1
        return result

    def anchor_catalog_page(self, artifact, query="", start=0, size=64):
        """Page an artifact's valid anchors without publishing the whole catalog."""
        if not 0 <= start <= 10**9 or not 1 <= size <= 64 or len(query) > 100:
            raise ValueError("Invalid anchor catalog page")
        # A complete ID is the usual jump from a review or trace. Avoid
        # scanning every range in a large artifact for that lookup.
        exact = self.anchors.get(query.strip().upper()) if query.strip() else None
        if exact is not None:
            items = []
            if start == 0 and exact["valid"] and exact["artifact"] == artifact:
                span = exact["snapshot"]["span"]
                items.append(dict(id=exact["id"], kind="Anchor", valid=True, artifact=artifact,
                                  snapshot={"span": span},
                                  label=f'{exact["id"]} · L{span["startLine"]}–{span["endLine"]}'))
            return dict(items=items, next=None)
        index = self.anchor_indexes.get(artifact)
        rows = index[0] if index else self.small_anchors_by_artifact.get(artifact, ())
        needle = query.strip().lower()
        items = []
        pos = min(start, len(rows))
        stop = min(len(rows), pos + 4096)
        while pos < stop and len(items) < size:
            anchor = rows[pos]
            pos += 1
            span = anchor["snapshot"]["span"]
            label = f'{anchor["id"]} · L{span["startLine"]}–{span["endLine"]}'
            if needle in label.lower():
                items.append(dict(id=anchor["id"], kind="Anchor", valid=True,
                                  artifact=artifact, snapshot={"span": span}, label=label))
        return dict(items=items, next=pos if pos < len(rows) else None)

    def anchor_page(self, artifact, line, start=0, size=64):
        if not 1 <= line or not 0 <= start <= 10**9 or not 1 <= size <= 64:
            raise ValueError("Invalid anchor page")
        index = self.anchor_indexes.get(artifact)
        if not index:
            # Even a compact catalog can contain thousands of overlapping
            # anchors. Build its line index once for paged navigation.
            with self.selection_lock:
                index = self.small_page_indexes.get(artifact)
                if index is None:
                    anchors = sorted(self.small_anchors_by_artifact.get(artifact, ()),
                        key=lambda a: (a["snapshot"]["span"]["startLine"],
                                       a["snapshot"]["span"]["endLine"], a["id"]))
                    if not anchors:
                        return dict(items=[], total=0)
                    starts, ends = [], []
                    for anchor in anchors:
                        span = anchor["snapshot"]["span"]
                        starts.append(span["startLine"])
                        ends.append(span["endLine"] - int(span["endLine"] > span["startLine"] and span["endColumn"] == 1))
                    base = 1 << (len(anchors) - 1).bit_length()
                    minimum = array("q", [2**63 - 1]) * (base * 2)
                    maximum = array("q", [0]) * (base * 2)
                    for i, end in enumerate(ends):
                        minimum[base+i] = maximum[base+i] = end
                    for i in range(base-1, 0, -1):
                        minimum[i] = min(minimum[i*2], minimum[i*2+1])
                        maximum[i] = max(maximum[i*2], maximum[i*2+1])
                    index = anchors, starts, sorted(ends), (base, minimum, maximum), None, None
                    self.small_page_indexes[artifact] = index
        anchors, starts, ends, tree, _, _ = index
        stop = bisect_right(starts, line)
        total = stop - bisect_left(ends, line)
        base, minimum, maximum = tree
        items, skip = [], start

        def visit(node, left, right):
            nonlocal skip
            if left >= stop or maximum[node] < line or len(items) >= size:
                return
            if minimum[node] >= line:
                count = min(right, stop) - left
                if skip >= count:
                    skip -= count
                    return
                begin = left + skip
                items.extend(a["id"] for a in anchors[begin:min(left + count, begin + size - len(items))])
                skip = 0
                return
            middle = (left + right) // 2
            visit(node * 2, left, middle)
            visit(node * 2 + 1, middle, right)

        if start < total:
            visit(1, 0, base)
        return dict(items=items, total=total)

    def _indexed_selection_window(self, artifact, first, last, end_column):
        index = self.anchor_indexes.get(artifact)
        if not index:
            return None
        _, starts, ends, _, _, _ = index
        last_visible = last - int(last > first and end_column == 1)
        stop = bisect_right(starts, last_visible)
        # Very broad selections still use the asynchronously built coordinate
        # index. Bound synchronous work on the HTTP request thread.
        return (index, stop) if stop - bisect_left(ends, first) <= DIRECT_SELECTION_LIMIT else None

    def warm_selection(self, artifact, coordinates=None):
        """Start at most one background index build per artifact and snapshot."""
        if self.lazy_anchors and artifact not in self.anchor_indexes:
            return "ready"
        if coordinates and self._indexed_selection_window(artifact, coordinates[0], coordinates[2], coordinates[3]):
            return "ready"
        with self.selection_lock:
            if artifact in self.selection_indexes:
                return "ready"
            job = self.selection_jobs.get(artifact)
            if job is not None:
                if job.done():
                    self.selection_jobs.pop(artifact, None)
                    try:
                        job.result()
                    except Exception as exc:
                        raise SelectionBuildError("範囲索引を構築できません。") from exc
                else:
                    return "building"
            if not _SELECTION_BUILD_SLOTS.acquire(blocking=False):
                return "busy"
            job = self.selection_jobs[artifact] = Future()
        def build():
            try:
                self.selection_page(artifact, 1, 1, 1, 2)
                job.set_result(None)
            except BaseException as exc:
                job.set_exception(exc)
            finally:
                _SELECTION_BUILD_SLOTS.release()
                with self.selection_lock:
                    if job.exception() is None and self.selection_jobs.get(artifact) is job:
                        self.selection_jobs.pop(artifact, None)
                    # Failed jobs are retained briefly for error reporting.
                    for key in list(self.selection_jobs):
                        if len(self.selection_jobs) <= 4:
                            break
                        if self.selection_jobs[key].done():
                            self.selection_jobs.pop(key)
        try:
            Thread(target=build, daemon=True, name="sael-selection-index").start()
        except RuntimeError:
            with self.selection_lock:
                self.selection_jobs.pop(artifact, None)
            _SELECTION_BUILD_SLOTS.release()
            raise
        return "building"

    def selection_page(self, artifact, first, column, last, end_column, start=0, size=20, *, collect=None):
        """Page anchors overlapping a half-open Unicode source selection."""
        begin, end = (first, column), (last, end_column)
        if (min(first, column, last, end_column) < 1 or begin >= end
                or not 0 <= start <= 10**9 or not 1 <= size <= 64):
            raise ValueError("Invalid source selection")
        if self.lazy_anchors and artifact not in self.anchor_indexes:
            return dict(items=[], total=0)
        indexed = self._indexed_selection_window(artifact, first, last, end_column)
        if indexed:
            anchors, _, _, (base, _, maximum), _, _ = indexed[0]
            stop = indexed[1]
            begin, end = (first, column), (last, end_column)
            key = artifact, first, column, last, end_column
            with self.selection_lock:
                matches = self.selection_matches.get(key)
                if matches is not None:
                    self.selection_matches.move_to_end(key)
            if matches is None:
                matches = []
                stack = [(1, 0, base)]
                while stack:
                    node, left, right = stack.pop()
                    if left >= stop or maximum[node] < first:
                        continue
                    if right - left == 1:
                        anchor = anchors[left]
                        s = anchor["snapshot"]["span"]
                        a, b = (s["startLine"], s["startColumn"]), (s["endLine"], s["endColumn"])
                        if a < end and b > begin:
                            matches.append((a, b, anchor["id"]))
                    else:
                        middle = (left + right) // 2
                        stack.extend(((node * 2 + 1, middle, right), (node * 2, left, middle)))
                matches.sort()
                # Snapshots are immutable. Share bounded results across pages and
                # reverse lookup without rescanning dense source ranges.
                with self.selection_lock:
                    if key not in self.selection_matches:
                        self.selection_matches[key] = matches
                        self.selection_match_weight += len(matches)
                        while len(self.selection_matches) > 64 or self.selection_match_weight > 32_768:
                            _, evicted = self.selection_matches.popitem(last=False)
                            self.selection_match_weight -= len(evicted)
                    else:
                        matches = self.selection_matches[key]
                        self.selection_matches.move_to_end(key)
            if collect is not None:
                for _, _, anchor_id in matches:
                    collect(anchor_id)
                return
            return dict(total=len(matches), start=start, items=[
                dict(id=key, start=a, end=b, match=(
                    "exact" if (a, b) == (begin, end) else "contains" if a <= begin and b >= end
                    else "contained" if begin <= a and end >= b else "overlap"))
                for a, b, key in matches[start:start + size]])
        with self.selection_lock:
            index = self.selection_indexes.get(artifact)
            if index is not None:
                self.selection_indexes.move_to_end(artifact)
            future = self.selection_builds.get(artifact)
            owner = index is None and future is None
            if owner:
                future = self.selection_builds[artifact] = Future()
        if index is None and not owner:
            index = future.result()
        elif owner:
            try:
                candidates = self.anchor_indexes.get(artifact)
                selected = (candidates[0] if candidates else
                            self.small_anchors_by_artifact.get(artifact, ()))
                max_column = max((max(a["snapshot"]["span"]["startColumn"],
                                      a["snapshot"]["span"]["endColumn"]) for a in selected), default=1)
                stride = 1 << max_column.bit_length()
                spans = []
                for anchor in selected:
                    s = anchor["snapshot"]["span"]
                    spans.append((s["startLine"] * stride + s["startColumn"],
                                  s["endLine"] * stride + s["endColumn"], anchor["id"]))
                del selected
                spans.sort()
                starts = [s[0] for s in spans]
                ends = sorted(s[1] for s in spans)
                base = 1 << max(0, len(spans) - 1).bit_length()
                compact = not spans or max(ends[-1], starts[-1]) < 2**64
                storage = (lambda values: array("Q", values)) if compact else list
                starts, ends = storage(starts), storage(ends)
                minimum, maximum = storage([0]) * (2 * base), storage([0]) * (2 * base)
                for i, (_, stop, _) in enumerate(spans):
                    minimum[base + i] = maximum[base + i] = stop
                for i in range(base - 1, 0, -1):
                    a, b = minimum[i*2], minimum[i*2+1]
                    minimum[i] = min(a, b) if a and b else a or b
                    maximum[i] = max(maximum[i*2], maximum[i*2+1])
                index = spans, starts, ends, base, minimum, maximum, stride
            except BaseException as exc:
                with self.selection_lock:
                    self.selection_builds.pop(artifact, None)
                    future.set_exception(exc)
                raise
            with self.selection_lock:
                self.selection_indexes[artifact] = index
                self.selection_weight += len(spans)
                while (len(self.selection_indexes) > 1 and
                       (len(self.selection_indexes) > 4 or self.selection_weight > 200_000)):
                    _, evicted = self.selection_indexes.popitem(last=False)
                    self.selection_weight -= len(evicted[0])
                self.selection_builds.pop(artifact, None)
                future.set_result(index)
        spans, starts, ends, base, minimum, maximum, stride = index
        begin = first * stride + min(column, stride)
        end = last * stride + min(end_column, stride)
        stop = bisect_left(starts, end)
        from bisect import bisect_right
        total = stop - bisect_right(ends, begin)
        if collect is not None:
            def collect_node(node, left, right):
                if left >= stop or maximum[node] <= begin:
                    return
                if minimum[node] > begin:
                    for position in range(left, min(right, stop)):
                        collect(spans[position][2])
                    return
                middle = (left + right) // 2
                collect_node(node * 2, left, middle)
                collect_node(node * 2 + 1, middle, right)
            collect_node(1, 0, base)
            return
        items, skip = [], start
        def visit(node, left, right):
            nonlocal skip
            if left >= stop or len(items) >= size or maximum[node] <= begin:
                return
            if minimum[node] > begin:
                count = min(right, stop) - left
                if skip >= count:
                    skip -= count
                    return
                lo = left + skip
                for a, b, key in spans[lo:min(left + count, lo + size - len(items))]:
                    match = ("exact" if (a, b) == (begin, end) else "contains" if a <= begin and b >= end
                             else "contained" if begin <= a and end >= b else "overlap")
                    items.append(dict(id=key, start=divmod(a, stride), end=divmod(b, stride), match=match))
                skip = 0
                return
            middle = (left + right) // 2
            visit(node * 2, left, middle)
            visit(node * 2 + 1, middle, right)
        if start < total:
            visit(1, 0, base)
        return dict(items=items, total=total, start=start)

    def matrix_page(self, profile, searchId=None, **query):
        cancel = self.matrix_searches.begin(searchId) if searchId else None
        try:
            return self._matrix_page(profile, cancel, **query)
        finally:
            if searchId:
                self.matrix_searches.finish(searchId)

    def _matrix_page(self, profile, cancel, **query):
        if self.matrix_index is None:
            while not self.matrix_lock.acquire(timeout=0.1):
                check_cancel(cancel)
            try:
                check_cancel(cancel)
                if self.matrix_index is None:
                    self.matrix_index = MatrixIndex(self.records.values(), profile, cancel=cancel)
            finally:
                self.matrix_lock.release()
        return self.matrix_index.page(cancel=cancel, **query)

    def window(self, rid):
        position = bisect_left(self.ids, rid)
        if position == len(self.ids) or self.ids[position] != rid:
            raise KeyError(rid)
        start = position // WINDOW * WINDOW
        queue = self.ids[start:start + WINDOW]
        owners = set(queue)
        # A composite needs the complete descendant set, including children
        # outside the current page. Expand each ID only once even on a cycle.
        compact = False
        for parent in queue:
            for child in self.parents.get(parent, ()):
                if child not in owners:
                    queue.append(child)
                    owners.add(child)
                    if len(queue) > SUBTREE_WINDOW_LIMIT:
                        compact = True
                        break
            if compact:
                break
        if not compact and sum(self.implementation_counts[key] for key in queue) > IMPLEMENTATION_WINDOW_LIMIT:
            compact = True
        if not compact and sum(self.implementation_ref_counts[key] for key in queue) > IMPLEMENTATION_REF_WINDOW_LIMIT:
            # A single trace can contain enough ranges to overwhelm the initial window.
            compact = True
        if not compact and sum(len(self.verified_links.get(key, ())) for key in queue) > VERIFIED_WINDOW_LIMIT:
            compact = True
        if not compact and sum(len(self.patterns_by_requirement.get(key, ())) +
                               len(self.linked_patterns.get(key, ())) for key in queue) > PATTERN_WINDOW_LIMIT:
            compact = True
        if compact:
            # A single composite must not hydrate every descendant's traces
            # in the browser. Return its aggregated implementation instead.
            queue = [rid]
        remote_patterns = compact and (len(self.patterns_by_requirement.get(rid, ())) +
                                       len(self.linked_patterns.get(rid, ())) > PATTERN_WINDOW_LIMIT or
                                       len(self.verified_links.get(rid, ())) > VERIFIED_WINDOW_LIMIT)
        if remote_patterns:
            page = self.pattern_page(rid)
            patterns = set()
        else:
            patterns = {pattern_id for key in queue
                        for pattern_id in self.patterns_by_requirement.get(key, ())}
            patterns.update(pattern for key in queue for pattern in self.linked_patterns.get(key, ()))
        rows = [self.patterns[key] for key in sorted(patterns)]
        deferred = self.window_deferred_patterns(sorted(patterns))
        for key in sorted(patterns):
            rows.extend(self.history.get(key, ()))
        rows = list({r["id"]:r for r in rows}.values())
        selected_traces = set()
        for key in queue + sorted(patterns):
            links = self.non_implementation_links if compact else self.links
            for t in links.get(key, ()):
                if t["reviewState"] == "rejected" or (t["reviewState"] == "stale" and t["relation"] != "implemented_by"):
                    continue
                if key in deferred and t["relation"] in ("observed_by", "realized_by"):
                    continue
                if remote_patterns and t["relation"] == "verified_by":
                    continue
                if t["id"] not in selected_traces:
                    rows.append(trace_for_window(t))
                    selected_traces.add(t["id"])
                    rows.extend(self.history.get(t["id"], ()))
        for key in queue:
            row = self.records[key]
            item = {name:row[name] for name in ("id","kind","title","statement","parent",
                        "verificationScope","execution","sourceAnchors","acceptance","applicability",
                        "requiredRelations","outOfProfileRtlLinkCount") if name in row}
            if len(row["sourceAnchors"]) > 5000:
                item["deferredSourceCount"] = len(row["sourceAnchors"])
                # Individual IDs remain available through trace-dock-sources.
                # Avoid transferring an unbounded ID list in every catalog page.
                item["sourceAnchors"] = []
                item["sourcePreview"] = next((self.anchors[a] for a in row["sourceAnchors"]
                    if a in self.anchors and self.anchors[a]["valid"]), None)
            else:
                rows.extend(self.anchors[a] for a in row["sourceAnchors"] if a in self.anchors)
            rows.append(item)
        # Many medium-sized verification edges can exceed the same wire budget.
        verification_refs = sum(row.get("deferredAnchorCount", len(row["anchors"]))
                                for row in rows if row.get("kind") == "Trace" and row["relation"] == "verified_by")
        if verification_refs > TRACE_WINDOW_REF_BUDGET:
            rows = [dict(row, anchors=[], deferredAnchorCount=row.get("deferredAnchorCount", len(row["anchors"])))
                    if row.get("kind") == "Trace" and row["relation"] == "verified_by" else row for row in rows]
        for key in {a["anchorId"] for t in rows if t.get("kind")=="Trace" for a in t["anchors"]}:
            if key in self.anchors:
                rows.append(self.anchors[key])
        # Component definitions are heavier than the compact catalog. Hydrate
        # only those explicitly allocated to the selected requirement window.
        component_ids = {t["to"]["id"] for t in rows if t.get("kind") == "Trace"
                         and t.get("relation") == "allocated_to"
                         and self.records.get(t["to"]["id"], {}).get("kind") == "Component"}
        rows.extend(self.records[key] for key in sorted(component_ids))
        rows = list({r["id"]:r for r in rows}.values())
        incoming, deferred_owners = self.pattern_incoming(patterns)
        result = dict(loaded=queue, records=rows, incoming=incoming)
        if deferred_owners:
            result["deferredPatternOwners"] = deferred_owners
        if deferred:
            result["deferredPatterns"] = deferred
        if remote_patterns:
            result["patternPage"] = {key: page[key] for key in ("ids", "total", "offset")}
            result["records"].extend(page["records"])
            result["incoming"].update(page["incoming"])
            if page.get("deferredPatternOwners"):
                result.setdefault("deferredPatternOwners", {}).update(page["deferredPatternOwners"])
            if page.get("deferredPatterns"):
                result.setdefault("deferredPatterns", {}).update(page["deferredPatterns"])
            result["deferredVerified"] = {rid: len(self.verified_links.get(rid, ()))}
        if compact:
            result["impact"] = {"id": rid, "value": self.impact_page(rid)}
        return result

    def pattern_incoming(self, patterns):
        incoming, deferred = {}, {}
        for key in patterns:
            owners = self.by_pattern.get(key, ())
            if len(owners) > PATTERN_OWNER_LIMIT:
                deferred[key] = len(owners) + sum(r not in owners for r in self.patterns[key].get("requirements", ()))
            elif owners:
                incoming[key] = sorted(owners)
        return incoming, deferred

    def pattern_owner_page(self, pattern, start=0):
        if pattern not in self.patterns:
            raise KeyError(pattern)
        if not 0 <= start <= 10**9:
            raise ValueError("Invalid pattern owner page")
        with self.pattern_id_lock:
            owners = self.pattern_owner_cache.get(pattern)
            if owners is not None:
                self.pattern_owner_cache.move_to_end(pattern)
            future = self.pattern_owner_builds.get(pattern)
            build = owners is None and future is None
            if build:
                future = self.pattern_owner_builds[pattern] = Future()
        if owners is None and not build:
            owners = future.result()
        elif build:
            try:
                owners = tuple(sorted(set(self.by_pattern.get(pattern, ())) |
                                      set(self.patterns[pattern].get("requirements", ()))))
            except BaseException as exc:
                with self.pattern_id_lock:
                    self.pattern_owner_builds.pop(pattern, None)
                    future.set_exception(exc)
                raise
            with self.pattern_id_lock:
                self.pattern_owner_cache[pattern] = owners
                self.pattern_owner_weight += len(owners)
                while len(self.pattern_owner_cache) > 1 and (len(self.pattern_owner_cache) > 8 or self.pattern_owner_weight > 100_000):
                    _, removed = self.pattern_owner_cache.popitem(last=False)
                    self.pattern_owner_weight -= len(removed)
                self.pattern_owner_builds.pop(pattern, None)
                future.set_result(owners)
        return dict(total=len(owners), start=start, items=owners[start:start + 20])

    def question_support_page(self, rid, parent_id, valid_traces, start=0):
        """Page test and checker links for a selected requirement's pattern trace."""
        parent = self.records.get(parent_id)
        if (not parent or parent["kind"] != "Trace" or parent_id not in valid_traces
                or parent["from"]["id"] != rid or parent["relation"] != "verified_by"
                or parent["reviewState"] not in ("approved", "proposed")
                or parent["to"]["id"] not in self.patterns):
            raise KeyError(parent_id)
        if not isinstance(start, int) or not 0 <= start <= 10**9:
            raise ValueError("Invalid question support cursor")
        links = self.non_implementation_links.get(parent["to"]["id"], ())
        cursor, items = start, []
        while cursor < len(links):
            trace = links[cursor]
            cursor += 1
            if (trace["id"] not in valid_traces or trace["relation"] not in ("realized_by", "observed_by")
                    or trace["reviewState"] not in ("approved", "proposed")):
                continue
            items.append({k: trace[k] for k in ("id", "relation", "to", "reviewState", "from")})
            if len(items) == 20:
                break
        return dict(items=items, next=cursor if cursor < len(links) else None)

    def question_targets_page(self, rid, valid_traces, start=0):
        """Page direct comparison traces for an explicit local AI question."""
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if not isinstance(start, int) or not 0 <= start <= 10**9:
            raise ValueError("Invalid question target cursor")
        links = self.links.get(rid, ())
        items = []
        cursor = start
        while cursor < len(links):
            trace = links[cursor]
            cursor += 1
            if (trace["id"] not in valid_traces or trace["relation"] not in ("implemented_by", "verified_by")
                    or trace["reviewState"] not in ("approved", "proposed")):
                continue
            items.append({k: trace[k] for k in ("id", "relation", "to", "reviewState")})
            if len(items) == 20:
                break
        return dict(items=items, next=cursor if cursor < len(links) else None)

    def verified_trace_page(self, rid, start=0):
        if rid not in self.records or self.records[rid]["kind"] not in ("Requirement", "VerificationPattern"):
            raise KeyError(rid)
        if not 0 <= start <= 10**9:
            raise ValueError("Invalid verified trace page")
        links = (self.pattern_review_links if rid in self.patterns else self.verified_links).get(rid, ())
        items = []
        for trace in links[start:start + 20]:
            items.append({key: trace[key] for key in ("id", "kind", "from", "to", "relation", "reviewState")})
        return dict(total=len(links), start=start, items=items)

    def pattern_ids(self, rid):
        with self.pattern_id_lock:
            if rid in self.pattern_id_cache:
                self.pattern_id_cache.move_to_end(rid)
                return self.pattern_id_cache[rid]
        ids = tuple(sorted(set(self.patterns_by_requirement.get(rid, ())) |
                           set(self.linked_patterns.get(rid, ()))))
        with self.pattern_id_lock:
            if rid in self.pattern_id_cache:
                return self.pattern_id_cache[rid]
            self.pattern_id_cache[rid] = ids
            self.pattern_id_weight += len(ids)
            while len(self.pattern_id_cache) > 1 and (
                    len(self.pattern_id_cache) > 8 or self.pattern_id_weight > 100_000):
                _, old = self.pattern_id_cache.popitem(last=False)
                self.pattern_id_weight -= len(old)
        return ids

    def _iter_pattern_fields(self, pattern):
        if pattern not in self.patterns:
            raise KeyError(pattern)
        for trace in self.non_implementation_links.get(pattern, ()):
            if trace["reviewState"] in ("rejected", "stale"):
                continue
            kind = {"observed_by": "observed", "realized_by": "stimulus"}.get(trace["relation"])
            if not kind:
                continue
            for ref in trace["anchors"]:
                anchor = self.anchors.get(ref["anchorId"])
                if anchor and anchor["valid"]:
                    yield (kind, trace["from"].get("fieldId", ""), anchor,
                           trace["reviewState"] == "approved", trace["id"])

    def pattern_fields(self, pattern):
        """Index verification links by field, preserving trace and anchor order."""
        if pattern not in self.patterns:
            raise KeyError(pattern)
        with self.pattern_field_lock:
            cached = self.pattern_field_indexes.get(pattern)
            if cached is not None:
                self.pattern_field_indexes.move_to_end(pattern)
                return cached
            future = self.pattern_field_builds.get(pattern)
            owner = future is None
            if owner:
                future = self.pattern_field_builds[pattern] = Future()
        if not owner:
            return future.result()
        try:
            fields, count = defaultdict(list), 0
            for kind, field, anchor, approved, trace_id in self._iter_pattern_fields(pattern):
                fields[kind, field].append((anchor, approved, trace_id))
                count += 1
            value = fields, count
        except BaseException as exc:
            with self.pattern_field_lock:
                self.pattern_field_builds.pop(pattern, None)
                future.set_exception(exc)
            raise
        with self.pattern_field_lock:
            self.pattern_field_indexes[pattern] = value
            self.pattern_field_weight += count
            self.pattern_field_indexes.move_to_end(pattern)
            while len(self.pattern_field_indexes) > 1 and (
                    len(self.pattern_field_indexes) > 4 or self.pattern_field_weight > 200_000):
                _, (_, removed) = self.pattern_field_indexes.popitem(last=False)
                self.pattern_field_weight -= removed
            self.pattern_field_builds.pop(pattern, None)
            future.set_result(value)
        return value

    def window_deferred_patterns(self, patterns):
        """Defer medium-sized patterns together when their window exceeds the wire budget."""
        summaries = {key: summary for key in patterns
                     if (summary := self.deferred_pattern(key, force=True))}
        counts = {key: sum(field["total"] for field in summary)
                  for key, summary in summaries.items()}
        over_budget = sum(counts.values()) > TRACE_WINDOW_REF_BUDGET
        return {key: summary for key, summary in summaries.items()
                if over_budget or counts[key] > PATTERN_LINK_DEFER}

    def deferred_pattern(self, pattern, force=False):
        with self.pattern_field_lock:
            if pattern in self.pattern_field_summaries:
                self.pattern_field_summaries.move_to_end(pattern)
                count, summary = self.pattern_field_summaries[pattern]
                return summary if count and (force or count > PATTERN_LINK_DEFER) else None
            future = self.pattern_summary_builds.get(pattern)
            owner = future is None
            if owner:
                future = self.pattern_summary_builds[pattern] = Future()
        if not owner:
            count, summary = future.result()
            return summary if count and (force or count > PATTERN_LINK_DEFER) else None
        try:
            def order(anchor):
                span = anchor["snapshot"]["span"]
                return (self.records.get(anchor["artifact"], {}).get("path", ""),
                        span["startLine"], span["startColumn"], anchor["id"])
            fields, orders, count = {}, {}, 0
            for kind, field, anchor, approved, _ in self._iter_pattern_fields(pattern):
                count += 1
                item = fields.setdefault((kind, field), dict(kind=kind, field=field, total=0,
                                      approvedFirst={}, candidateFirst={}))
                item["total"] += 1
                artifact_kind = self.records.get(anchor["artifact"], {}).get("artifactKind", "")
                first = item["approvedFirst" if approved else "candidateFirst"]
                previous = first.get(artifact_kind)
                if previous and previous["id"] == anchor["id"]:
                    continue
                key = kind, field, approved, artifact_kind
                position = order(anchor)
                if key not in orders or position < orders[key]:
                    first[artifact_kind] = anchor
                    orders[key] = position
            result = count, list(fields.values())
        except BaseException as exc:
            with self.pattern_field_lock:
                self.pattern_summary_builds.pop(pattern, None)
                future.set_exception(exc)
            raise
        with self.pattern_field_lock:
            self.pattern_field_summaries[pattern] = result
            self.pattern_field_summaries.move_to_end(pattern)
            while len(self.pattern_field_summaries) > 128:
                self.pattern_field_summaries.popitem(last=False)
            self.pattern_summary_builds.pop(pattern, None)
            future.set_result(result)
        return result[1] if count and (force or count > PATTERN_LINK_DEFER) else None

    def trace_preview_page(self, trace, start=0):
        if not 0 <= start <= 10**9:
            raise ValueError("Invalid trace preview page")
        row = self.records[trace]
        if row["kind"] != "Trace":
            raise KeyError(trace)
        source = self.records.get(row["from"]["id"], {}).get("sourceAnchors", [])
        with self.trace_order_lock:
            ordered = self.trace_orders.get(trace)
            if ordered is not None:
                self.trace_orders.move_to_end(trace)
        if ordered is None:
            ordered = sorted(row["anchors"], key=lambda ref: ref["order"])
            with self.trace_order_lock:
                if trace not in self.trace_orders:
                    self.trace_orders[trace] = ordered
                    self.trace_order_weight += len(ordered)
                    while len(self.trace_orders) > 1 and (len(self.trace_orders) > 32 or self.trace_order_weight > 200_000):
                        _, removed = self.trace_orders.popitem(last=False)
                        self.trace_order_weight -= len(removed)
        stop = start + 20
        ids = list(source[start:stop])
        ids.extend(ref["anchorId"] for ref in ordered[max(0, start-len(source)):max(0, stop-len(source))])
        return dict(total=len(source)+len(ordered), start=start, ids=ids)

    def pattern_field_page(self, pattern, kind, field, start=0):
        if kind not in ("observed", "stimulus") or not 0 <= start <= 10**9:
            raise ValueError("Invalid pattern field page")
        summary = self.deferred_pattern(pattern)
        if summary is None:
            fields, _ = self.pattern_fields(pattern)
            links = fields.get((kind, field), ())
            return dict(total=len(links), start=start, items=[
                dict(anchor=anchor, approved=approved, traceId=trace_id)
                for anchor, approved, trace_id in links[start:start + 20]])
        key = pattern, kind, field
        with self.pattern_field_lock:
            cursor = self.pattern_field_cursors.get(key)
        if cursor is None:
            total = next((item["total"] for item in summary
                          if item["kind"] == kind and item["field"] == field), 0)
            if start >= total:
                return dict(total=total, start=start, items=[])
            with self.pattern_field_lock:
                cursor = self.pattern_field_cursors.setdefault(
                    key, dict(lock=Lock(), iterator=None, position=0, total=total))
        with self.pattern_field_lock:
            self.pattern_field_cursors[key] = cursor
            self.pattern_field_cursors.move_to_end(key)
            while len(self.pattern_field_cursors) > 8:
                self.pattern_field_cursors.popitem(last=False)
        total = cursor["total"]
        if start >= total:
            return dict(total=total, start=start, items=[])
        from itertools import islice
        with cursor["lock"]:
            if cursor["iterator"] is None or start < cursor["position"]:
                cursor["iterator"] = ((a, ok, tid) for k, f, a, ok, tid
                    in self._iter_pattern_fields(pattern) if k == kind and f == field)
                cursor["position"] = 0
            skip = start - cursor["position"]
            try:
                links = list(islice(cursor["iterator"], skip, skip + 20))
            except BaseException:
                cursor["iterator"], cursor["position"] = None, 0
                raise
            cursor["position"] = start + len(links)
        return dict(total=total, start=start, items=[
            dict(anchor=a, approved=ok, traceId=tid) for a, ok, tid in links])

    def pattern_catalog(self, rid, query='', sort='id', descending=False, start=0, profile=None,
                        *, evidence=None, evidence_profile=None, valid_traces=None):
        """Page lightweight pattern summaries across the entire requirement scope."""
        if rid not in self.records or self.records[rid]['kind'] != 'Requirement':
            raise KeyError(rid)
        sortable = ('id', 'title', 'method', 'viewpoints', 'profiles', 'preconditions',
                    'stimulus', 'expected', 'lifecycle', 'verification')
        if (not isinstance(query, str) or len(query) > 128 or sort not in sortable
                or type(descending) is not bool or type(start) is not int or not 0 <= start <= 10**9):
            raise ValueError('Invalid pattern catalog query')
        if sort == 'verification' and (evidence is None or evidence_profile is None or valid_traces is None):
            raise ValueError('Verification sorting requires snapshot evidence')
        query = query.casefold().strip()
        key = rid, query, sort, descending, profile, evidence_profile if sort == 'verification' else None
        with self.pattern_catalog_lock:
            ids = self.pattern_catalog_cache.get(key)
            if ids is not None:
                self.pattern_catalog_cache.move_to_end(key)
            else:
                future = self.pattern_catalog_builds.get(key)
                owner = future is None
                if owner:
                    future = self.pattern_catalog_builds[key] = Future()
        if ids is None:
            if not owner:
                ids = future.result()
            else:
                try:
                    ids = self._build_pattern_catalog(rid, query, sort, descending, profile,
                                                     evidence, evidence_profile, valid_traces)
                except BaseException as exc:
                    with self.pattern_catalog_lock:
                        self.pattern_catalog_builds.pop(key, None)
                        future.set_exception(exc)
                    raise
                with self.pattern_catalog_lock:
                    self.pattern_catalog_cache[key] = ids
                    self.pattern_catalog_weight += len(ids)
                    while len(self.pattern_catalog_cache) > 1 and (
                            len(self.pattern_catalog_cache) > 16 or self.pattern_catalog_weight > 200_000):
                        _, old = self.pattern_catalog_cache.popitem(last=False)
                        self.pattern_catalog_weight -= len(old)
                    self.pattern_catalog_builds.pop(key, None)
                    future.set_result(ids)
        items = []
        for pid in ids[start:start + 50]:
            p = self.patterns[pid]
            items.append(dict(id=pid, title=p['title'], method=p.get('method', ''),
                              lifecycle=p.get('lifecycle', ''), profiles=p.get('profiles', []),
                              viewpoints=p.get('viewpoints', []),
                              preconditions=[e.get('text', '') for e in p.get('preconditions', [])[:2]],
                              stimulus=[e.get('action', '') for e in p.get('stimulus', [])[:2]],
                              expected=[e.get('expected', '') for e in p.get('expected', [])[:2]],
                              expectedCount=len(p.get('expected', []))))
        return dict(items=items, total=len(ids), start=start, next=start + 50 if start + 50 < len(ids) else None)

    def _build_pattern_catalog(self, rid, query, sort, descending, profile,
                               evidence, evidence_profile, valid_traces):
        ids = [pid for pid in self.pattern_ids(rid)
               if (profile is None or profile in self.patterns[pid].get('profiles', []))
               and (not query or any(query in str(self.patterns[pid].get(field, '')).casefold()
                    for field in ('id', 'title', 'method', 'viewpoints')))]
        from pattern_catalog_evidence import summarize, verification_sort_key
        def sort_value(pid):
            if sort == 'verification':
                summary = summarize(self, evidence, pid, evidence_profile, valid_traces)
                return verification_sort_key(summary), pid
            value = self.patterns[pid].get(sort, '')
            if sort in ('preconditions', 'stimulus', 'expected'):
                field = {'preconditions': 'text', 'stimulus': 'action', 'expected': 'expected'}[sort]
                value = [entry.get(field, '') for entry in value[:2]]
            parts = value if isinstance(value, list) else [value]
            return tuple(str(part).casefold() for part in parts), pid
        ids.sort(key=sort_value, reverse=descending)
        return ids

    def pattern_page(self, rid, start=0, pattern=None):
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if not isinstance(start, int) or not 0 <= start <= 10**9:
            raise ValueError("Invalid pattern page")
        ids = self.pattern_ids(rid)
        if pattern is not None:
            from bisect import bisect_left
            pos = bisect_left(ids, pattern)
            if pos == len(ids) or ids[pos] != pattern:
                raise KeyError(pattern)
            start = pos // PATTERN_PAGE * PATTERN_PAGE
        selected = ids[start:start + PATTERN_PAGE]
        rows = [self.patterns[key] for key in selected]
        deferred = self.window_deferred_patterns(selected)
        for key in selected:
            rows.extend(self.history.get(key, ()))
            for trace in self.non_implementation_links.get(key, ()):
                if trace["reviewState"] in ("rejected", "stale"):
                    continue
                if key in deferred and trace["relation"] in ("observed_by", "realized_by"):
                    continue
                wire_trace = trace_for_window(trace)
                rows.append(wire_trace)
                rows.extend(self.history.get(trace["id"], ()))
                rows.extend(self.anchors[ref["anchorId"]] for ref in wire_trace["anchors"]
                            if ref["anchorId"] in self.anchors)
        incoming, deferred_owners = self.pattern_incoming(selected)
        result = dict(ids=selected, total=len(ids), offset=start,
                      records=list({row["id"]: row for row in rows}.values()), incoming=incoming)
        if deferred_owners:
            result["deferredPatternOwners"] = deferred_owners
        if deferred:
            result["deferredPatterns"] = deferred
        return result

    def impact_page(self, rid, start=0, include_ranges=True):
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if not isinstance(start, int) or start < 0 or start > 10**9:
            raise ValueError("Invalid impact page")
        impact = self.implementation(rid)
        page = dict(targets=impact["targets"][start:start + IMPACT_PAGE],
                    targetCount=len(impact["targets"]), offset=start)
        if include_ranges:
            page.update(direct=impact["direct"], indirect=impact["indirect"], components=impact["components"],
                        activeCount=impact["activeCount"], active=impact["representatives"],
                        followAnchor=impact["followAnchor"], previewAnchor=impact["previewAnchor"],
                        rtlLinkStates=impact["rtlLinkStates"])
        return page

    def impact_files(self, rid, start=0):
        """Page the complete file distribution of linked ranges, including unresolved counts."""
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if type(start) is not int or not 0 <= start <= 10**9:
            raise ValueError("Invalid impact file page")
        impact = self.implementation(rid)
        def build():
            files, positions, unresolved = {}, {}, 0
            for position, target in enumerate(impact["targets"]):
                anchor = target.get("anchor")
                if not anchor or not anchor.get("valid"):
                    unresolved += 1
                    continue
                aid = anchor["artifact"]
                positions.setdefault(aid, array("Q")).append(position)
                item = files.setdefault(aid, dict(artifact=aid, path=self.records.get(aid, {}).get("path"),
                    count=0, activeCount=0, firstAnchor=None, firstOffset=position // IMPACT_PAGE * IMPACT_PAGE))
                item["count"] += 1
                if target.get("anyActive", True):
                    item["activeCount"] += 1
                    if item["firstAnchor"] is None:
                        item.update(firstAnchor=anchor["id"], firstOffset=position // IMPACT_PAGE * IMPACT_PAGE)
            return list(files.values()), unresolved, positions
        files, unresolved, _ = self._navigation_index(impact, "impactFileDistribution", build)
        return dict(items=files[start:start + IMPACT_PAGE], total=len(files), unresolved=unresolved,
                    targetCount=len(impact["targets"]), offset=start,
                    next=start + IMPACT_PAGE if start + IMPACT_PAGE < len(files) else None)

    def impact_file_ranges(self, rid, artifact, start=0):
        """Page linked ranges within one file, retaining their global navigation positions."""
        if type(start) is not int or not 0 <= start <= 10**9:
            raise ValueError("Invalid impact range page")
        self.impact_files(rid)
        impact = self.implementation(rid)
        _, _, positions = impact["impactFileDistribution"]
        if artifact not in positions:
            raise KeyError(artifact)
        indexes = positions[artifact]
        items = []
        for position in indexes[start:start + IMPACT_PAGE]:
            target = impact["targets"][position]
            anchor = target["anchor"]
            items.append(dict(anchorId=anchor["id"], span=anchor.get("snapshot", {}).get("span"),
                              active=target.get("anyActive", True), position=position))
        return dict(items=items, total=len(indexes), offset=start,
                    next=start + IMPACT_PAGE if start + IMPACT_PAGE < len(indexes) else None)

    @staticmethod
    def _navigation_index(impact, key, build):
        """Build a navigation index once without blocking other range operations."""
        with impact["_rangeLock"]:
            if key in impact:
                return impact[key]
            builds = impact.setdefault("navigationBuilds", {})
            future = builds.get(key)
            owner = future is None
            if owner:
                future = builds[key] = Future()
        if not owner:
            return future.result()
        try:
            value = build()
        except BaseException as exc:
            with impact["_rangeLock"]:
                builds.pop(key, None)
                future.set_exception(exc)
            raise
        with impact["_rangeLock"]:
            impact[key] = value
            builds.pop(key, None)
            future.set_result(value)
        return value

    def impact_step(self, rid, direction, anchor_id=None, proposed_only=False):
        """Navigate RTL targets in impact-page order without fetching intervening pages."""
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if direction not in (-1, 1) or type(proposed_only) is not bool:
            raise ValueError("Invalid impact navigation")
        impact = self.implementation(rid)
        def build_steps():
            # Store only target positions; anchors already live in targets.
            positions, all_steps, proposed_steps = {}, array("Q"), array("Q")
            for position, target in enumerate(impact["targets"]):
                anchor = target["anchor"]
                if not anchor:
                    continue
                positions[anchor["id"]] = position
                if (not target.get("anyActive", True) or not anchor["valid"] or
                        self.records.get(anchor["artifact"], {}).get("artifactKind") != "rtl"):
                    continue
                all_steps.append(position)
                if target["anyProposed"]:
                    proposed_steps.append(position)
            return positions, (all_steps, proposed_steps)
        positions, variants = self._navigation_index(impact, "rtlSteps", build_steps)
        steps = variants[int(proposed_only)]
        position = positions.get(anchor_id)
        if anchor_id is not None and position is None:
            raise KeyError(anchor_id)
        if not steps:
            return None
        if position is None:
            index = 0 if direction > 0 else len(steps) - 1
        else:
            index = (bisect_right(steps, position) if direction > 0
                     else bisect_left(steps, position) - 1)
        if not 0 <= index < len(steps):
            return None
        position = steps[index]
        return dict(anchor=impact["targets"][position]["anchor"],
                    offset=position // IMPACT_PAGE * IMPACT_PAGE)

    def trace_dock_sources(self, rid, start=0):
        """Page the requirement's source anchors without expanding trace pairs."""
        req = self.records.get(rid)
        if not req or req["kind"] != "Requirement":
            raise KeyError(rid)
        refs = req.get("sourceAnchors", [])
        if type(start) is not int or not 0 <= start <= len(refs):
            raise ValueError("Invalid source page")
        items = []
        for aid in refs[start:start + IMPACT_PAGE]:
            anchor = self.anchors.get(aid)
            artifact = self.records.get(anchor.get("artifact"), {}) if anchor else {}
            items.append(dict(id=aid, artifactPath=artifact.get("path"), anchor={k: anchor[k] for k in
                ("id", "kind", "valid", "artifact", "snapshot")} if anchor else None))
        return dict(items=items, total=len(refs), offset=start)

    def _source_range_index(self, rid):
        """Group registered source anchors once for file and range navigation."""
        def build():
            groups = {}
            files = {}
            unresolved = []
            for aid in dict.fromkeys(self.records[rid].get("sourceAnchors", ())):
                anchor = self.anchors.get(aid)
                if not anchor or not anchor["valid"]:
                    unresolved.append(dict(id=aid, state="invalid" if anchor else "missing",
                                           artifact=anchor.get("artifact") if anchor else None))
                    continue
                artifact = anchor["artifact"]
                record = self.records.get(artifact, {})
                line = anchor["snapshot"]["span"]["startLine"]
                groups.setdefault(artifact, []).append(anchor)
                if artifact not in files:
                    files[artifact] = dict(id=artifact, path=record.get("path", artifact),
                                           kind=record.get("artifactKind"), firstLine=line, count=0)
                files[artifact]["count"] += 1
                files[artifact]["firstLine"] = min(files[artifact]["firstLine"], line)
            return dict(groups=groups, unresolved=unresolved,
                        files=sorted(files.values(), key=lambda f: (f["path"].casefold(), f["id"])))
        return self._cached_impact(("source-files", rid), build)

    def unresolved_sources(self, rid, start=0):
        req = self.records.get(rid)
        if not req or req["kind"] != "Requirement":
            raise KeyError(rid)
        if type(start) is not int or not 0 <= start <= 10**9:
            raise ValueError("Invalid source page")
        rows = self._source_range_index(rid)["unresolved"]
        return dict(items=rows[start:start+50], total=len(rows), offset=start)

    def source_files(self, rid, start=0, query=""):
        """List source artifacts for a requirement without returning all anchors."""
        req = self.records.get(rid)
        if not req or req["kind"] != "Requirement":
            raise KeyError(rid)
        if type(start) is not int or not 0 <= start <= 10**9 or not isinstance(query, str) or len(query) > 128:
            raise ValueError("Invalid source files query")

        index = self._source_range_index(rid)
        files = index["files"]
        needle = query.casefold()
        matching = [f for f in files if needle in f["path"].casefold() or needle in f["id"].casefold()] if needle else files
        return dict(items=matching[start:start+50], total=len(matching), offset=start,
                    totalRanges=sum(f["count"] for f in matching), unresolvedCount=len(index["unresolved"]))

    def source_locations(self, rid, artifact, start=0):
        """Page exact source anchors in file order for one requirement."""
        req = self.records.get(rid)
        if not req or req["kind"] != "Requirement":
            raise KeyError(rid)
        if type(start) is not int or not 0 <= start <= 10**9 or not isinstance(artifact, str):
            raise ValueError("Invalid source locations query")

        def build():
            rows = list(self._source_range_index(rid)["groups"].get(artifact, ()))
            rows.sort(key=lambda a: (a["snapshot"]["span"]["startLine"],
                                     a["snapshot"]["span"]["startColumn"], a["id"]))
            return {"rows": rows}

        rows = self._cached_impact(("source-locations", rid, artifact), build)["rows"]
        return dict(items=[{k: a[k] for k in ("id", "valid", "artifact", "snapshot")}
                           for a in rows[start:start+50]], total=len(rows), offset=start)

    def trace_dock_page(self, rid, start=0, state="all", query="", role=""):
        """Page review records, including inactive links, without changing follow ranges."""
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if (not isinstance(query, str) or len(query) > 128 or "\0" in query
                or not isinstance(role, str) or len(role) > 64 or "\0" in role):
            raise ValueError("Invalid trace dock search")
        query = query.strip().casefold()
        if not isinstance(start, int) or not 0 <= start <= 10**9 or state not in {
                "all", "approved", "proposed", "reproposed", "deferred", "stale", "rejected", "invalid"}:
            raise ValueError("Invalid trace dock page")

        def dock_refs(trace):
            # An unbound trace still needs an inspectable row. This placeholder
            # belongs to the view and never changes the registered trace.
            return trace["anchors"] or ({"anchorId": None, "role": trace.get("role"), "missing": True},)

        def count():
            queue, seen = [rid], {rid}
            for owner in queue:
                for child in self.parents.get(owner, ()):
                    if child not in seen:
                        seen.add(child)
                        queue.append(child)
            counts = dict.fromkeys(("all", "approved", "proposed", "reproposed", "deferred", "stale", "rejected", "invalid"), 0)
            range_counts = {name: dict(resolved=0, unresolved=0) for name in counts}
            role_counts = {name: {} for name in counts} if not role else None
            points = {name: [] for name in counts}
            matches = {} if query or role else None
            for owner_index, owner in enumerate(queue):
                for trace_index, trace in enumerate(self.implementation_review_links.get(owner, ())):
                    refs = dock_refs(trace)
                    if query or role:
                        trace_fields = (owner, trace["id"], trace.get("rationale"), trace.get("relation"),
                                        trace.get("to", {}).get("id"))
                        if not role and any(query in str(field).casefold() for field in trace_fields if field is not None):
                            # A whole-trace match needs no per-anchor index array.
                            matches[owner_index, trace_index] = None
                            size = len(refs)
                        else:
                            selected_refs = array("Q")
                            whole_trace = query and any(query in str(field).casefold()
                                for field in trace_fields if field is not None)
                            for ref_index, ref in enumerate(refs):
                                if role and ref.get("role") != role:
                                    continue
                                anchor = self.anchors.get(ref["anchorId"], {})
                                artifact = self.records.get(anchor.get("artifact"), {})
                                fields = (ref.get("role"), ref["anchorId"], artifact.get("id"), artifact.get("path"))
                                if not query or whole_trace or any(query in str(field).casefold() for field in fields if field is not None):
                                    selected_refs.append(ref_index)
                            if selected_refs:
                                matches[owner_index, trace_index] = selected_refs
                            size = len(selected_refs)
                    else:
                        size = len(refs)
                    for selected in ("all", trace["reviewState"]):
                        ordinal = counts[selected]
                        first = (-ordinal) % DOCK_CHECKPOINT_STRIDE
                        for ref_index in range(first, size, DOCK_CHECKPOINT_STRIDE):
                            points[selected].append((owner_index, trace_index, ref_index))
                        counts[selected] += size
                    selected_refs = (range(len(refs)) if matches is None or
                        matches.get((owner_index, trace_index), ()) is None else
                        matches.get((owner_index, trace_index), ()))
                    for ref_index in selected_refs:
                        if role_counts is not None:
                            ref_role = refs[ref_index].get("role") or ""
                            for selected in ("all", trace["reviewState"]):
                                role_counts[selected][ref_role] = role_counts[selected].get(ref_role, 0) + 1
                        anchor = self.anchors.get(refs[ref_index].get("anchorId")) or {}
                        span = (anchor.get("snapshot") or {}).get("span")
                        valid = (anchor.get("valid") and isinstance(span, dict) and
                                 all(type(span.get(k)) is int for k in
                                     ("startLine", "startColumn", "endLine", "endColumn")))
                        field = "resolved" if valid else "unresolved"
                        range_counts["all"][field] += 1
                        if trace["reviewState"] != "all":
                            range_counts[trace["reviewState"]][field] += 1
            return {"counts": counts, "rangeCounts": range_counts, "roleCounts": role_counts,
                    "owners": tuple(queue), "points": points, "matches": matches}

        index = self._cached_impact(("trace-dock-count", rid, query, role), count)
        total = index["counts"][state]

        def entries(point):
            first_owner, first_trace, first_ref = point
            owners = index["owners"]
            for owner_index in range(first_owner, len(owners)):
                owner = owners[owner_index]
                traces = self.implementation_review_links.get(owner, ())
                trace_start = first_trace if owner_index == first_owner else 0
                for trace_index in range(trace_start, len(traces)):
                    trace = traces[trace_index]
                    if state != "all" and trace["reviewState"] != state:
                        continue
                    ref_start = first_ref if (owner_index, trace_index) == (first_owner, first_trace) else 0
                    refs = index["matches"].get((owner_index, trace_index), ()) if query or role else None
                    if refs is None:
                        refs = range(len(dock_refs(trace)))
                    for ref_position in range(ref_start, len(refs)):
                        yield owner, trace, dock_refs(trace)[refs[ref_position]]

        from itertools import islice
        key = (rid, state, query, role)
        with self.impact_lock:
            cursor = self.dock_cursors.get(key)
            if cursor is None:
                cursor = {"lock": Lock(), "position": 0, "iterator": None, "pages": OrderedDict()}
                self.dock_cursors[key] = cursor
            self.dock_cursors.move_to_end(key)
            while len(self.dock_cursors) > 4:
                self.dock_cursors.popitem(last=False)
        with cursor["lock"]:
            page = cursor["pages"].get(start)
            if page is None:
                if start >= total:
                    return dict(items=[], total=total, offset=start, counts=dict(index["counts"]),
                                rangeCounts=index["rangeCounts"], roleCounts=index["roleCounts"])
                if cursor["iterator"] is None or start < cursor["position"] or start - cursor["position"] >= DOCK_CHECKPOINT_STRIDE:
                    checkpoint = start // DOCK_CHECKPOINT_STRIDE
                    cursor.update(iterator=entries(index["points"][state][checkpoint]),
                                  position=checkpoint * DOCK_CHECKPOINT_STRIDE)
                skip = start - cursor["position"]
                try:
                    page = tuple(islice(cursor["iterator"], skip, skip + IMPACT_PAGE))
                except BaseException:
                    cursor.update(iterator=None, position=0)
                    raise
                cursor["position"] = start + len(page)
                cursor["pages"][start] = page
                while len(cursor["pages"]) > 16:
                    cursor["pages"].popitem(last=False)
            else:
                # A back/forward navigation must not rewind the active iterator.
                cursor["pages"].move_to_end(start)
        items = []
        for owner, trace, ref in page:
            anchor = self.anchors.get(ref["anchorId"])
            compact = ({k: anchor[k] for k in ("id", "kind", "valid", "artifact", "snapshot")}
                       if anchor else None)
            artifact = self.records.get(anchor.get("artifact")) if anchor else None
            items.append(dict(anchor=compact, ref=ref, owner=owner,
                artifact={k: artifact.get(k) for k in ("id", "path", "revision")} if artifact else None,
                trace={k: trace.get(k) for k in
                       ("id", "reviewState", "rationale", "relation", "origin", "revision", "scope", "from", "to")}))
        return dict(items=items, total=total, offset=start, counts=dict(index["counts"]),
                    rangeCounts=index["rangeCounts"], roleCounts=index["roleCounts"])

    def _iter_reason_refs(self, rid, anchor):
        queue, visited = [rid], {rid}
        for node in queue:
            for child in self.parents.get(node, ()):
                if child not in visited:
                    visited.add(child)
                    queue.append(child)
            for trace in self.impact_links.get(node, ()):
                if trace["relation"] != "implemented_by" or trace["reviewState"] == "rejected":
                    continue
                for ref in trace["anchors"]:
                    if ref["anchorId"] == anchor:
                        yield trace["id"], ref, node

    def _reason_index(self, rid, anchor):
        """Keep a bounded, lazily built index for repeatedly paging dense links."""
        key = (rid, anchor)
        with self.impact_lock:
            cached = self.reason_indexes.get(key)
            if cached is not None:
                self.reason_indexes.move_to_end(key)
                return cached
            future = self.reason_index_builds.get(key)
            owner = future is None
            if owner:
                future = self.reason_index_builds[key] = Future()
        if not owner:
            return future.result()
        try:
            entries = tuple(self._iter_reason_refs(rid, anchor))
        except BaseException as exc:
            with self.impact_lock:
                self.reason_index_builds.pop(key, None)
                future.set_exception(exc)
            raise
        with self.impact_lock:
            self.reason_indexes[key] = entries
            self.reason_index_weight += len(entries)
            while self.reason_index_weight > 200_000 or len(self.reason_indexes) > 4:
                _, evicted = self.reason_indexes.popitem(last=False)
                self.reason_index_weight -= len(evicted)
            self.reason_index_builds.pop(key, None)
            future.set_result(entries)
        return entries

    def impact_reason_page(self, rid, anchor, start=0):
        """Page trace rationales without retaining every edge in the impact index."""
        if not isinstance(start, int) or not 0 <= start <= 10**9:
            raise ValueError("Invalid reason page")
        key = (rid, anchor, start)
        with self.impact_lock:
            cached = self.reason_pages.get(key)
            if cached is not None:
                self.reason_pages.move_to_end(key)
                return cached
            future = self.reason_builds.get(key)
            owner = future is None
            if owner:
                future = self.reason_builds[key] = Future()
        if not owner:
            return future.result()
        try:
            impact = self.implementation(rid)
            target = impact["_targetsByAnchor"].get(anchor)
            if target is None:
                raise KeyError(anchor)
            total = target["count"]
            items = []
            if start < min(total, 20) and min(start + 20, total) <= len(target["refs"]):
                refs = [(entry["t"]["id"], entry["ref"], entry["node"]["id"])
                        for entry in target["refs"][start:start + 20]]
            elif start >= total:
                refs = ()
            elif total <= REASON_INDEX_LIMIT:
                refs = self._reason_index(rid, anchor)[start:start + 20]
            else:
                refs = self._large_reason_page(rid, anchor, start)
            for trace_id, ref, node in refs:
                trace = self.records[trace_id]
                items.append(dict(ref=ref, node={"id": node}, t={name: trace.get(name) for name in
                                  ("id", "reviewState", "rationale")}))
            result = dict(items=items, total=total, start=start)
        except BaseException as exc:
            with self.impact_lock:
                self.reason_builds.pop(key, None)
                future.set_exception(exc)
            raise
        with self.impact_lock:
            self.reason_pages[key] = result
            self.reason_pages.move_to_end(key)
            while len(self.reason_pages) > 16:
                self.reason_pages.popitem(last=False)
            self.reason_builds.pop(key, None)
            future.set_result(result)
        return result

    def _large_reason_page(self, rid, anchor, start):
        """Resume large reason scans without retaining every trace reference."""
        from itertools import islice
        key = (rid, anchor)
        with self.impact_lock:
            cursor = self.reason_cursors.get(key)
            if cursor is None:
                cursor = {"lock": Lock(), "position": 0, "iterator": None}
                self.reason_cursors[key] = cursor
            self.reason_cursors.move_to_end(key)
            while len(self.reason_cursors) > 4:
                self.reason_cursors.popitem(last=False)
        with cursor["lock"]:
            if cursor["iterator"] is None or start < cursor["position"]:
                cursor["iterator"] = self._iter_reason_refs(rid, anchor)
                cursor["position"] = 0
            skip = start - cursor["position"]
            try:
                items = list(islice(cursor["iterator"], skip, skip + 20))
            except BaseException:
                cursor["iterator"] = None
                cursor["position"] = 0
                raise
            cursor["position"] = start + len(items)
            return items

    def prepare_ranges(self, impact, artifact=None):
        """Summarize once; build sorted paint indexes only for requested artifacts."""
        self._prepare_range_groups(impact)
        with impact["_rangeLock"]:
            if artifact is None or artifact in impact["rangeIndexes"]:
                return
            anchors = impact["rangeAnchors"].get(artifact)
            if not anchors:
                return
            future = impact["rangeBuilds"].get(artifact)
            owner = future is None
            if owner:
                future = impact["rangeBuilds"][artifact] = Future()
        if not owner:
            future.result()
            return
        try:
            index = self._paint_index(anchors)
        except BaseException as exc:
            with impact["_rangeLock"]:
                impact["rangeBuilds"].pop(artifact, None)
                future.set_exception(exc)
            raise
        with impact["_rangeLock"]:
            impact["rangeIndexes"][artifact] = index
            impact["rangeBuilds"].pop(artifact, None)
            future.set_result(index)

    def _group_range_anchors(self, impact):
        by_artifact = defaultdict(list)
        active_count = 0
        anchors = (map(self.anchors.get, impact["sourceAnchorIds"])
                   if "sourceAnchorIds" in impact else
                   (target["anchor"] for target in impact["targets"] if target.get("anyActive", True)))
        for anchor in anchors:
            if anchor and anchor["valid"]:
                by_artifact[anchor["artifact"]].append(anchor)
                active_count += 1
        return by_artifact, active_count

    def _prepare_range_groups(self, impact):
        # Large source lists must not hold the range lock during traversal.
        with impact["_rangeLock"]:
            if "rangeAnchors" in impact:
                return
            future = impact.get("rangeGroupBuild")
            owner = future is None
            if owner:
                future = impact["rangeGroupBuild"] = Future()
        if not owner:
            future.result()
            return
        try:
            by_artifact, active_count = self._group_range_anchors(impact)
        except BaseException as exc:
            with impact["_rangeLock"]:
                impact.pop("rangeGroupBuild", None)
                future.set_exception(exc)
            raise
        with impact["_rangeLock"]:
            impact.update(activeCount=active_count,
                          representatives=[items[0] for items in by_artifact.values()],
                          rangeAnchors=by_artifact, rangeIndexes={}, rangeBuilds={})
            impact.pop("rangeGroupBuild", None)
            future.set_result(None)

    @staticmethod
    def _paint_index(anchors):
        # Keep paint intervals compact. Materialize wire records only for the
        # requested source window, even when the artifact has many anchors.
        ordered = sorted(anchors, key=lambda a: (a["snapshot"]["span"]["startLine"],
                                                  a["snapshot"]["span"]["startColumn"]))
        ranges = []
        for anchor in ordered:
            span = anchor["snapshot"]["span"]
            start = span["startLine"], span["startColumn"]
            end = span["endLine"], span["endColumn"]
            if ranges and start <= ranges[-1][2:4]:
                last = ranges[-1]
                if end > last[2:4]:
                    ranges[-1] = (last[0], last[1], *end, last[4], last[5])
            else:
                ranges.append((*start, *end, anchor["id"], anchor["artifact"]))
        single, multi, starts, ends = [], [], [], []
        single_starts, multi_ends = [], []
        for item in ranges:
            starts.append(item[:2])
            ends.append(item[2:4])
            if item[0] == item[2]:
                single.append(item)
                single_starts.append(item[:2])
            else:
                multi.append(item)
                multi_ends.append(item[2])
        return dict(starts=starts, ends=ends, ranges=ranges, multiEnds=multi_ends, multi=multi,
                    single=single, singleStarts=single_starts)

    @staticmethod
    def _paint_record(item):
        sl, sc, el, ec, aid, artifact = item
        return dict(id=aid, kind="Anchor", valid=True, artifact=artifact,
                    snapshot={"span": dict(startLine=sl, startColumn=sc, endLine=el, endColumn=ec)})

    def _paint_impact(self, rid, *, source_only=False, verification=False, artifact_kind=None,
                      approved_only=False, proposed_only=False):
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if source_only:
            return self._cached_impact(("source-paint", rid), lambda: {
                "sourceAnchorIds": self.records[rid].get("sourceAnchors", ())})
        if verification:
            return self.verification_impact(rid, artifact_kind, approved_only)
        source = self.implementation(rid)
        if not (proposed_only or approved_only):
            return source
        key = "proposedImpact" if proposed_only else "approvedImpact"
        with source["_rangeLock"]:
            if key not in source:
                targets = [target for target in source["targets"] if (
                    target["anyProposed"] if proposed_only else target["anyApproved"])]
                source[key] = {"targets": targets, "_rangeLock": Lock()}
            return source[key]

    def impact_overview(self, rid, artifact, lines, *, approved_only=False, proposed_only=False):
        """Return bounded whole-file occupancy buckets for linked paint ranges."""
        if type(lines) is not int or lines < 1 or (approved_only and proposed_only):
            raise ValueError("Invalid impact overview")
        impact = self._paint_impact(rid, approved_only=approved_only, proposed_only=proposed_only)
        self.prepare_ranges(impact, artifact)
        with impact["_rangeLock"]:
            cache = impact.setdefault("overviewCache", {})
            key = artifact, lines
            if key in cache:
                return cache[key]
            index = impact["rangeIndexes"].get(artifact)
            builds = impact.setdefault("overviewBuilds", {})
            future = builds.get(key)
            owner = future is None
            if owner:
                future = builds[key] = Future()
        if not owner:
            return future.result()
        try:
            count = min(512, lines)
            # Difference array marks occupied buckets without expanding long spans.
            delta = [0] * (count + 1)
            for sl, sc, el, ec, *_ in index["ranges"] if index else ():
                last = el - int(el > sl and ec == 1)
                if sl > lines or last < 1:
                    continue
                a = min(count - 1, (sl - 1) * count // lines)
                b = min(count - 1, (last - 1) * count // lines)
                delta[a] += 1
                delta[b + 1] -= 1
            result, active = [], 0
            for i in range(count):
                active += delta[i]
                result.append(bool(active))
        except BaseException as exc:
            with impact["_rangeLock"]:
                builds.pop(key, None)
                future.set_exception(exc)
            raise
        with impact["_rangeLock"]:
            if len(cache) >= 8:
                cache.pop(next(iter(cache)))
            cache[key] = result
            builds.pop(key, None)
            future.set_result(result)
        return result

    def impact_ranges(self, rid, artifact, first, last, columns=None, column_first=None, column_last=None,
                      verification=False, artifact_kind=None, approved_only=False, proposed_only=False,
                      binary=False, include_next=False, source_only=False):
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        if not 1 <= first <= last or last - first >= 192:
            raise ValueError("Invalid source range")
        if columns is not None and not 1 <= columns <= 8192:
            raise ValueError("Invalid column limit")
        if include_next and columns is None:
            raise ValueError("Next column requires a column limit")
        if column_first is not None or column_last is not None:
            if (columns is not None or first != last or column_first is None or column_last is None
                    or not 1 <= column_first < column_last or column_last - column_first > 8192):
                raise ValueError("Invalid column window")
        if proposed_only and (verification or approved_only):
            raise ValueError("Conflicting range states")
        impact = self._paint_impact(rid, source_only=source_only, verification=verification,
                                    artifact_kind=artifact_kind, approved_only=approved_only,
                                    proposed_only=proposed_only)
        self.prepare_ranges(impact, artifact)
        index = impact["rangeIndexes"].get(artifact)
        if not index:
            return b"" if binary else []
        if column_first is not None:
            # All merged intervals are disjoint and ordered. Seek directly to
            # both ends of the Unicode window, including multiline intervals.
            begin = bisect_right(index["ends"], (first, column_first))
            stop = bisect_left(index["starts"], (last, column_last))
            result = (index["ranges"][i] for i in range(begin, stop))
            return pack_paint_ranges_binary(result) if binary else [self._paint_record(item) for item in result]
        if columns is None:
            ends, ranges = index["ends"], index["ranges"]
        else:
            ends, ranges = index["multiEnds"], index["multi"]
        start = bisect_left(ends, first if columns is not None else (first, 0))

        def intersecting_ranges():
            for i in range(start, len(ranges)):
                item = ranges[i]
                if item[0] > last:
                    break
                yield item

        result = intersecting_ranges()
        if columns is not None:
            # Stream sorted single-line ranges into the wire encoder. Dense
            # windows need not allocate and sort a second list of every span.
            def single_ranges():
                starts = index["singleStarts"]
                begin = bisect_left(starts, (first, 0))
                limit = bisect_left(starts, (last + 1, 0), begin)
                while begin < limit:
                    line = starts[begin][0]
                    stop = bisect_right(starts, (line, columns), begin, limit)
                    for pos in range(begin, stop):
                        yield index["single"][pos]
                    if include_next:
                        # Retain only the next off-screen start on each line.
                        following = bisect_right(index["starts"], (line, columns))
                        if (following < len(index["ranges"]) and index["starts"][following][0] == line
                                and index["ranges"][following][2] == line):
                            yield index["ranges"][following]
                    begin = bisect_left(starts, (line + 1, 0), stop, limit)
            # Intervals are disjoint and sorted by start, so tuple ordering
            # already gives the same order without allocating a key per span.
            result = merge(result, single_ranges())
        return pack_paint_ranges_binary(result) if binary else [self._paint_record(item) for item in result]

    def impact_has_anchor(self, rid, anchor):
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        impact = self.implementation(rid)
        target = impact["_targetsByAnchor"].get(anchor)
        return bool(target and target["anyActive"] and target["anchor"] and target["anchor"]["valid"])

    def implementation(self, rid):
        return self._cached_impact(rid, lambda: self._build_implementation(rid))

    def trace_edge_window(self, rid, artifact, first, last, state,
                          source_artifact=None, source_first=None, source_last=None, grouped=False, direct_only=False,
                          excluded_sources=(), excluded_destinations=(), only_anchor=None, _direction_only=False, selected_traces=()):
        """Return direct, exact trace endpoints intersecting a source window."""
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)
        allowed_states = ("approved", "proposed", "stale") if _direction_only else ("approved", "proposed")
        if state not in allowed_states or not 1 <= first <= last or last - first >= 192:
            raise ValueError("Invalid trace edge window")
        selected_traces = tuple(sorted(set(selected_traces)))
        if len(selected_traces) > 256:
            raise ValueError("Too many selected traces")
        excluded_sources, excluded_destinations = set(excluded_sources), set(excluded_destinations)
        if len(excluded_sources) > 32 or len(excluded_destinations) > 32:
            raise ValueError("Too many excluded trace endpoints")
        if any(value is not None for value in (source_artifact, source_first, source_last)):
            if (not source_artifact or source_first is None or source_last is None
                    or not 1 <= source_first <= source_last or source_last - source_first >= 192):
                raise ValueError("Invalid source edge window")
        # Trace geometry needs only endpoint indexes, not the full impact graph.
        impact = self._cached_impact(("trace-edges", rid), dict)
        with impact["_rangeLock"]:
            indexes = impact.setdefault("edgeIndexes", OrderedDict())
            builds = impact.setdefault("edgeIndexBuilds", {})
            key = (artifact, state, direct_only) if only_anchor is None else (artifact, state, direct_only, only_anchor)
            key = (*key, selected_traces) if selected_traces else key
            edge_index = indexes.get(key)
            if edge_index is not None:
                indexes.move_to_end(key)
            future = builds.get(key)
            build = edge_index is None and future is None
            if build:
                future = builds[key] = Future()
            source_indexes = impact.setdefault("sourceEdgeIndexes", OrderedDict())
        if build:
            try:
                entries = {}
                def candidates():
                    if selected_traces:
                        for trace_id in selected_traces:
                            trace = self.records.get(trace_id)
                            if not trace or trace.get("kind") != "Trace":
                                continue
                            owner = trace.get("from", {}).get("id")
                            current, seen = owner, set()
                            while current and current != rid and current not in seen and not direct_only:
                                seen.add(current)
                                current = self.records.get(current, {}).get("parent")
                            if current == rid:
                                yield owner, (trace,)
                        return
                    if only_anchor is not None:
                        for trace_id in self.traces_by_anchor.get(only_anchor, ()):
                            trace = self.records[trace_id]
                            owner = trace["from"]["id"]
                            current, seen = owner, set()
                            while current and current != rid and current not in seen and not direct_only:
                                seen.add(current)
                                current = self.records.get(current, {}).get("parent")
                            if current == rid:
                                yield owner, (trace,)
                        return
                    owners, visited = [rid], {rid}
                    for owner in owners:
                        for child in (() if direct_only else getattr(self, "parents", {}).get(owner, ())):
                            if child not in visited:
                                visited.add(child)
                                owners.append(child)
                        yield owner, self.impact_links.get(owner, ())
                for owner, traces in candidates():
                    for trace in traces:
                        if trace["relation"] != "implemented_by" or (trace["reviewState"] not in ("approved", "proposed")
                                if selected_traces else trace["reviewState"] != state):
                            continue
                        for ref in trace["anchors"]:
                            if only_anchor is not None and ref["anchorId"] != only_anchor:
                                continue
                            anchor = self.anchors.get(ref["anchorId"])
                            if anchor and anchor["valid"] and anchor["artifact"] == artifact:
                                span = anchor["snapshot"]["span"]
                                entries.setdefault((anchor["id"], owner, trace["id"]), (
                                    (span["startLine"], span["startColumn"]),
                                    (span["endLine"], span["endColumn"]), anchor, trace["id"], owner))
                ordered = sorted(entries.values(), key=lambda item: (item[0], item[1], item[2]["id"]))
                edge_index = IntervalIndex(ordered)
            except BaseException as exc:
                with impact["_rangeLock"]:
                    builds.pop(key, None)
                    future.set_exception(exc)
                raise
            with impact["_rangeLock"]:
                # Bound the number of artifact indexes retained per requirement.
                if len(indexes) >= 8:
                    indexes.popitem(last=False)
                indexes[key] = edge_index
                builds.pop(key, None)
                future.set_result(edge_index)
        elif edge_index is None:
            edge_index = future.result()
        offscreen = None
        if grouped and source_artifact and source_first is not None:
            # Count destination ranges outside the viewport without returning or
            # scanning all edges on every scroll. Only count owners with a valid
            # source in the displayed specification artifact.
            from bisect import bisect_left, bisect_right
            from operator import itemgetter
            summary_key = (key, source_artifact)
            with impact["_rangeLock"]:
                summaries = impact.setdefault("edgeDirectionIndexes", OrderedDict())
                builds = impact.setdefault("edgeDirectionBuilds", {})
                summary = summaries.get(summary_key)
                if summary is not None:
                    summaries.move_to_end(summary_key)
                future = builds.get(summary_key)
                build = summary is None and future is None
                if build:
                    future = builds[summary_key] = Future()
            if build:
                try:
                    owners = {}
                    rows = []
                    for row in edge_index.rows:
                        begin, end, anchor, trace, owner = row
                        if owner not in owners:
                            owners[owner] = []
                            seen = set()
                            for aid in self.records.get(owner, {}).get("sourceAnchors", ()):
                                source = self.anchors.get(aid)
                                if (aid not in seen and source and source.get("valid") and
                                        source["artifact"] == source_artifact):
                                    owners[owner].append(source)
                                    seen.add(aid)
                        if owners[owner]:
                            rows.append(row)
                    end_rows = sorted(rows, key=lambda row: row[1])
                    # Source counts are distinct ranges per owner, independent
                    # of the number of destination references on the trace.
                    source_rows = []
                    for owner, anchors in owners.items():
                        for anchor in anchors:
                            span = anchor["snapshot"]["span"]
                            source_rows.append(((span["startLine"], span["startColumn"]),
                                                (span["endLine"], span["endColumn"]), anchor, None, owner))
                    source_rows.sort(key=lambda row: row[0])
                    source_ends = sorted(source_rows, key=lambda row: row[1])
                    # Bisect the sorted rows directly instead of caching four
                    # more coordinate arrays for every artifact/state pair.
                    summary = (rows, end_rows, source_rows, source_ends)
                except BaseException as exc:
                    with impact["_rangeLock"]:
                        builds.pop(summary_key, None)
                        future.set_exception(exc)
                    raise
                with impact["_rangeLock"]:
                    summaries[summary_key] = summary
                    while len(summaries) > 4:
                        summaries.popitem(last=False)
                    builds.pop(summary_key, None)
                    future.set_result(summary)
            elif summary is None:
                summary = future.result()
            rows, end_rows, source_rows, source_end_rows = summary
            def jump_target(row):
                anchor, owner = row[2], row[4]
                return dict(artifact=anchor["artifact"], span=anchor["snapshot"]["span"], owner=owner)
            def directions(rows, end_rows, first, last, artifact):
                above = bisect_right(end_rows, (first, 1), key=itemgetter(1))
                below_start = bisect_left(rows, (last + 1, 1), key=itemgetter(0))
                return dict(above=above, below=len(rows) - below_start, state="selected" if selected_traces else state, artifact=artifact,
                            aboveTarget=jump_target(end_rows[above - 1]) if above else None,
                            belowTarget=jump_target(rows[below_start]) if below_start < len(rows) else None)
            offscreen = directions(rows, end_rows, first, last, artifact)
            offscreen["source"] = directions(source_rows, source_end_rows,
                                             source_first, source_last, source_artifact)
        if _direction_only:
            return offscreen
        if offscreen is not None and not selected_traces:
            states = {state: dict(offscreen)}
            for other_state in ("approved", "proposed", "stale"):
                if other_state != state:
                    states[other_state] = self.trace_edge_window(
                        rid, artifact, first, last, other_state, source_artifact, source_first, source_last,
                        grouped=True, direct_only=direct_only, only_anchor=only_anchor, _direction_only=True,
                        selected_traces=selected_traces)
            offscreen["states"] = states
        def grouped_result(groups, overflow):
            result = dict(groups=list(groups.values()), overflow=overflow)
            if offscreen is not None:
                result["offscreen"] = offscreen
            return result
        def source_window(owner):
            key = (owner, source_artifact)
            with impact["_rangeLock"]:
                builds = impact.setdefault("sourceEdgeBuilds", {})
                result = source_indexes.get(key)
                if result is not None:
                    source_indexes.move_to_end(key)
                future = builds.get(key)
                build = result is None and future is None
                if build:
                    future = builds[key] = Future()
            if not build:
                return result if result is not None else future.result()
            try:
                source_order = []
                for aid in self.records.get(owner, {}).get("sourceAnchors", ()):
                    anchor = self.anchors.get(aid)
                    if anchor and anchor["valid"] and (not source_artifact or anchor["artifact"] == source_artifact):
                        span = anchor["snapshot"]["span"]
                        source_order.append(((span["startLine"], span["startColumn"]),
                                             (span["endLine"], span["endColumn"]), anchor))
                source_order.sort(key=lambda item: (item[0], item[1], item[2]["id"]))
                result = IntervalIndex(source_order)
            except BaseException as exc:
                with impact["_rangeLock"]:
                    builds.pop(key, None)
                    future.set_exception(exc)
                raise
            with impact["_rangeLock"]:
                if len(source_indexes) >= 32:
                    source_indexes.popitem(last=False)
                source_indexes[key] = result
                builds.pop(key, None)
                future.set_result(result)
            return result
        visible_sources = {}
        def sources_for(owner):
            if owner in visible_sources:
                return visible_sources[owner]
            ids = self.records.get(owner, {}).get("sourceAnchors", ())
            if len(ids) <= 256:
                # Most requirements have only a few source anchors. Avoid
                # constructing and evicting a tree per owner when many RTL
                # links overlap the same viewport.
                rows = []
                for aid in ids:
                    anchor = self.anchors.get(aid)
                    if (not anchor or not anchor["valid"] or aid in excluded_sources
                            or source_artifact and anchor["artifact"] != source_artifact):
                        continue
                    span = anchor["snapshot"]["span"]
                    begin = (span["startLine"], span["startColumn"])
                    end = (span["endLine"], span["endColumn"])
                    if source_first is not None and (begin >= (source_last + 1, 1) or end <= (source_first, 1)):
                        continue
                    rows.append((begin, end, aid, anchor))
                rows.sort(key=lambda row: row[:3])
                visible_sources[owner] = [row[3] for row in rows[:9]]
                return visible_sources[owner]
            source_index = source_window(owner)
            sources = []
            rows = (source_index.overlap((source_first, 1), (source_last + 1, 1))
                    if source_first is not None else source_index.rows)
            for _, _, anchor in rows:
                if anchor["id"] in excluded_sources:
                    continue
                sources.append(anchor)
                if len(sources) == 9:
                    break
            visible_sources[owner] = sources
            return sources
        def endpoint(anchor):
            return dict(id=anchor["id"], artifact=anchor["artifact"], valid=True,
                        snapshot={"span": anchor["snapshot"]["span"]})
        edges = []
        groups, source_count, dest_count = {}, 0, 0
        if not edge_index.rows:
            return grouped_result(groups, False) if grouped else edges
        # Direct comparison has exactly one possible owner. Check its visible
        # specification ranges once, even when thousands of RTL ranges overlap.
        # Keep direction counts available for jumping back to an offscreen source.
        if direct_only and not sources_for(rid):
            return grouped_result(groups, False) if grouped else edges
        edge_rows = edge_index.overlap((first, 1), (last + 1, 1))
        if not direct_only and source_first is not None and len(edge_index.rows) > 1024:
            # A dense RTL line may reference thousands of unrelated source
            # owners. Seek the source window first, then visit only their
            # destination intervals. Preserve the original edge order.
            inverse_key = (key, source_artifact)
            with impact["_rangeLock"]:
                inverse = impact.setdefault("inverseEdgeIndexes", OrderedDict())
                builds = impact.setdefault("inverseEdgeBuilds", {})
                cached = inverse.get(inverse_key)
                future = builds.get(inverse_key)
                build = cached is None and future is None
                if build:
                    future = builds[inverse_key] = Future()
                if cached is not None:
                    inverse.move_to_end(inverse_key)
            if build:
                try:
                    by_owner = defaultdict(list)
                    for ordinal, row in enumerate(edge_index.rows):
                        by_owner[row[4]].append((row[0], row[1], ordinal, row))
                    source_rows = []
                    for owner in by_owner:
                        for aid in self.records.get(owner, {}).get("sourceAnchors", ()):
                            anchor = self.anchors.get(aid)
                            if anchor and anchor["valid"] and anchor["artifact"] == source_artifact:
                                span = anchor["snapshot"]["span"]
                                source_rows.append(((span["startLine"], span["startColumn"]),
                                                    (span["endLine"], span["endColumn"]), owner))
                    source_rows.sort()
                    owner_indexes = {owner: IntervalIndex(rows) if len(rows) > 256 else rows
                                     for owner, rows in by_owner.items()}
                    cached = IntervalIndex(source_rows), owner_indexes
                except BaseException as exc:
                    with impact["_rangeLock"]:
                        builds.pop(inverse_key, None)
                        future.set_exception(exc)
                    raise
                with impact["_rangeLock"]:
                    inverse[inverse_key] = cached
                    while len(inverse) > 4:
                        inverse.popitem(last=False)
                    builds.pop(inverse_key, None)
                    future.set_result(cached)
            elif cached is None:
                cached = future.result()
            source_index, owner_indexes = cached
            owners = set()
            for n, row in enumerate(source_index.overlap((source_first, 1), (source_last + 1, 1))):
                owners.add(row[2])
                if n >= 1023 or len(owners) > 256:
                    owners = None
                    break
            def matching_rows(owner):
                rows = owner_indexes[owner]
                if isinstance(rows, IntervalIndex):
                    return rows.overlap((first, 1), (last + 1, 1))
                return (row for row in rows if row[0] < (last + 1, 1) and row[1] > (first, 1))
            from heapq import merge
            if owners is not None:
                edge_rows = (item[3] for item in merge(*(matching_rows(owner) for owner in owners), key=lambda item: item[2]))
        for start, end, anchor, trace, owner in edge_rows:
            if anchor["id"] in excluded_destinations:
                continue
            if direct_only and owner != rid:
                continue
            if grouped:
                sources = sources_for(owner)
                if not sources:
                    continue
                group_key = (owner, trace)
                if group_key not in groups:
                    if direct_only and len(groups) >= 3:
                        return grouped_result(groups, True)
                    if dest_count >= 8 or source_count >= 8:
                        return grouped_result(groups, True)
                    visible = sources[:8 - source_count]
                    groups[group_key] = dict(owner=owner, trace=trace, state=self.records[trace]["reviewState"] if selected_traces else state,
                                             sources=[endpoint(s) for s in visible], destinations=[])
                    source_count += len(visible)
                    if len(visible) < len(sources):
                        groups[group_key]["destinations"].append(endpoint(anchor))
                        return grouped_result(groups, True)
                if dest_count >= 8:
                    return grouped_result(groups, True)
                groups[group_key]["destinations"].append(endpoint(anchor))
                dest_count += 1
                continue
            for source in sources_for(owner):
                edges.append(dict(source=endpoint(source), dest=endpoint(anchor), owner=owner, trace=trace, state=state))
                # One extra edge signals that the viewport has more links than
                # the overlay can draw. It is not itself rendered.
                if len(edges) == 9:
                    return edges
        return grouped_result(groups, False) if grouped else edges

    def verification_impact(self, rid, artifact_kind=None, approved_only=False, include_candidate=False):
        if rid not in self.records or self.records[rid]["kind"] != "Requirement":
            raise KeyError(rid)

        combined = artifact_kind in ("assertions", "tests")

        def build():
            # The comparison panes use the same pattern links. Partition them
            # in one traversal, retaining the original trace order in each pane.
            buckets = ({"assertions": ({}, {}), "tests": ({}, {})} if combined
                       else {artifact_kind: ({}, {})})
            for pattern in self.pattern_ids(rid):
                for trace in self.non_implementation_links.get(pattern, ()):
                    relation = trace["relation"]
                    if relation not in ("observed_by", "realized_by") or trace["reviewState"] in ("rejected", "stale"):
                        continue
                    for ref in trace["anchors"]:
                        anchor = self.anchors.get(ref["anchorId"])
                        if not anchor or not anchor["valid"]:
                            continue
                        kind = self.records.get(anchor["artifact"], {}).get("artifactKind")
                        if combined:
                            if kind in ("sva", "checker", "coverage"):
                                bucket = "assertions"
                            elif kind in ("test", "uvm"):
                                bucket = "tests"
                            else:
                                continue
                        else:
                            if artifact_kind and kind != artifact_kind:
                                continue
                            bucket = artifact_kind
                        if relation == "realized_by" and bucket not in ("test", "uvm", "tests"):
                            continue
                        anchors, approved = buckets[bucket]
                        anchors[anchor["id"]] = anchor
                        if trace["reviewState"] == "approved":
                            approved[anchor["id"]] = anchor

            return {"pending": buckets}

        key = ("verification-panes", rid) if combined else ("verification-pair", rid, artifact_kind)
        panes = self._cached_impact(key, build)

        def build_view():
            # Materialize only the requested pane. Concurrent callers share the
            # same build, and the temporary ID maps can be released afterwards.
            anchors, approved = panes["pending"][artifact_kind]
            def order(anchor):
                span = anchor["snapshot"]["span"]
                artifact = self.records.get(anchor["artifact"], {})
                return (artifact.get("path", ""), span["startLine"], span["startColumn"], anchor["id"])

            def summarize(items, follow):
                representatives = {}
                for anchor in items.values():
                    artifact = anchor["artifact"]
                    prior = representatives.get(artifact)
                    if prior is None or follow and order(anchor) < order(prior):
                        representatives[artifact] = anchor
                result = dict(targets=[dict(anchor=a) for a in items.values()], activeCount=len(items),
                              representatives=list(representatives.values()), _rangeLock=Lock())
                if follow:
                    result["followActive"] = sorted(result["representatives"], key=order)
                return result

            candidates = (anchor for aid, anchor in anchors.items() if aid not in approved)
            view = {"all": summarize(anchors, False), "approved": summarize(approved, True),
                    "candidateFirst": min(candidates, key=order, default=None)}
            with panes["_rangeLock"]:
                del panes["pending"][artifact_kind]
            return view

        pair = self._navigation_index(panes, ("view", artifact_kind), build_view)
        if include_candidate:
            return pair
        return pair["approved" if approved_only else "all"]

    def verification_page(self, rid, artifact_kind=None):
        pair = self.verification_impact(rid, artifact_kind, include_candidate=True)
        impact, approved = pair["all"], pair["approved"]
        return dict(active=impact["representatives"], activeCount=impact["activeCount"],
                    followActive=approved["followActive"], followCount=approved["activeCount"],
                    candidateFirst=pair["candidateFirst"])

    def verification_step(self, rid, artifact_kind, anchor_id=None, direction=1):
        if artifact_kind not in {"sva", "checker", "coverage", "test", "uvm"} or direction not in (-1, 1):
            raise ValueError("Invalid verification navigation")
        # Reuse the pane already loaded for highlighting. Individual kinds
        # must not compete for the two requirement cache slots during stepping.
        pane = "tests" if artifact_kind in ("test", "uvm") else "assertions"
        impact = self.verification_impact(rid, pane)

        def partition():
            buckets = defaultdict(list)
            for target in impact["targets"]:
                anchor = target["anchor"]
                kind = self.records[anchor["artifact"]]["artifactKind"]
                buckets[kind].append(anchor)
            return dict(buckets)

        buckets = self._navigation_index(impact, "verificationKinds", partition)

        def build_steps():
            # Each kind has its own build future. Only its builder touches
            # this list until the sorted order and positions are published.
            anchors = buckets.get(artifact_kind, [])
            anchors.sort(key=lambda a: (
                a["artifact"], a["snapshot"]["span"]["startLine"],
                a["snapshot"]["span"]["startColumn"], a["id"]))
            return anchors, {a["id"]: i for i, a in enumerate(anchors)}
        anchors, positions = self._navigation_index(impact, ("verificationSteps", artifact_kind), build_steps)
        if anchor_id is not None and anchor_id not in positions:
            raise KeyError(anchor_id)
        index = positions[anchor_id] + direction if anchor_id else (0 if direction == 1 else len(anchors) - 1)
        return anchors[index] if 0 <= index < len(anchors) else None

    def _cached_impact(self, rid, build):
        verification = isinstance(rid, tuple)
        cache = (self.dock_search_cache if verification and rid[0] == "trace-dock-count" and rid[2] else
                 self.dock_count_cache if verification and rid[0] == "trace-dock-count" else
                 self.source_locations_cache if verification and rid[0] == "source-locations" else
                 self.source_files_cache if verification and rid[0] == "source-files" else
                 self.source_paint_cache if verification and rid[0] == "source-paint" else
                 self.trace_edge_cache if verification and rid[0] == "trace-edges" else
                 self.verification_cache if verification else self.impact_cache)
        with self.impact_lock:
            if rid in cache:
                cache.move_to_end(rid)
                return cache[rid]
            future = self.impact_builds.get(rid)
            owner = future is None
            if owner:
                future = self.impact_builds[rid] = Future()
        if not owner:
            return future.result()
        try:
            value = build()
            value["_rangeLock"] = Lock()
        except BaseException as exc:
            with self.impact_lock:
                self.impact_builds.pop(rid, None)
                future.set_exception(exc)
            raise
        with self.impact_lock:
            cache[rid] = value
            while len(cache) > 2:
                cache.popitem(last=False)
            self.impact_builds.pop(rid, None)
            future.set_result(value)
        return value

    def _build_implementation(self, rid):
        queue, visited = [rid], {rid}
        groups, components = {}, {}
        representatives, active_count = {}, 0
        inherited_owners = {}
        direct = indirect = 0
        rtl_states = dict(approved=0, candidate=0, stale=0, unresolved=0, inactive=0)
        follow_anchor = follow_key = preview_anchor = preview_key = None

        def position(anchor):
            span = anchor["snapshot"]["span"]
            return span["startLine"], span["startColumn"], anchor["id"]

        def allocate(trace, owner, inherited=False):
            component = self.records.get(trace["to"]["id"])
            if not component or component["kind"] != "Component":
                return
            item = components.setdefault(component["id"], dict(component=component, allApproved=True,
                direct=0, indirect=0, inherited=0, inheritedFrom=[]))
            item["allApproved"] &= trace["reviewState"] == "approved"
            if inherited:
                item["inherited"] += 1
                owners = inherited_owners.setdefault(component["id"], set())
                if owner not in owners:
                    owners.add(owner)
                    item["inheritedFrom"].append(owner)
            elif owner == rid:
                item["direct"] += 1
            else:
                item["indirect"] += 1

        for owner in queue:
            for child in self.parents.get(owner, ()):
                if child not in visited:
                    visited.add(child)
                    queue.append(child)
            for trace in self.impact_links.get(owner, ()):
                if trace["relation"] == "implemented_by":
                    target = self.records.get(trace["to"]["id"], {})
                    for ref in trace["anchors"] or (None,):
                        anchor = self.anchors.get(ref["anchorId"]) if ref else None
                        artifact = self.records.get(anchor.get("artifact"), {}) if anchor else {}
                        if artifact.get("artifactKind") != "rtl" and target.get("artifactKind") != "rtl":
                            continue
                        review = trace["reviewState"]
                        state = ("stale" if review == "stale" else "inactive" if review == "rejected" else
                                 "unresolved" if not anchor or not anchor["valid"] else
                                 "approved" if review == "approved" else "candidate" if review == "proposed" else "inactive")
                        rtl_states[state] += 1
                if trace["reviewState"] == "rejected" or (trace["reviewState"] == "stale" and trace["relation"] != "implemented_by"):
                    continue
                if trace["relation"] == "allocated_to":
                    allocate(trace, owner)
                if trace["relation"] != "implemented_by":
                    continue
                if trace["reviewState"] != "stale":
                    if owner == rid:
                        direct += 1
                    else:
                        indirect += 1
                node = self.records.get(owner, {"id": owner})
                for ref in trace["anchors"]:
                    aid = ref["anchorId"]
                    anchor = self.anchors.get(aid)
                    if (anchor and anchor["valid"]
                            and self.records.get(anchor["artifact"], {}).get("artifactKind") == "rtl"):
                        span = anchor["snapshot"]["span"]
                        artifact = self.records.get(anchor["artifact"], {})
                        key = (owner != rid, artifact.get("path", ""), span["startLine"],
                               span["startColumn"], aid)
                        # Parent requirements expose child links in the range bar.
                        # Follow only a direct, approved implementation link.
                        if owner == rid and trace["reviewState"] == "approved" and (follow_key is None or key < follow_key):
                            follow_key, follow_anchor = key, {
                                k: anchor[k] for k in ("id", "kind", "valid", "artifact", "snapshot")}
                        elif trace["reviewState"] == "proposed" and (preview_key is None or key < preview_key):
                            preview_key, preview_anchor = key, {
                                k: anchor[k] for k in ("id", "kind", "valid", "artifact", "snapshot")}
                    group = groups.get(aid)
                    if group is None:
                        anchor = self.anchors.get(aid)
                        compact_anchor = ({key: anchor[key] for key in
                            ("id", "kind", "valid", "artifact", "snapshot")} if anchor else None)
                        group = groups[aid] = dict(anchor=compact_anchor, refs=[], count=0,
                                                  allApproved=True, anyApproved=False, anyProposed=False, roleCounts={},
                                                  anyDirect=False, anyIndirect=False, anyActive=False, anyStale=False)
                    group["count"] += 1
                    role = ref.get("role") or "役割未登録"
                    group["roleCounts"][role] = group["roleCounts"].get(role, 0) + 1
                    group["allApproved"] &= trace["reviewState"] == "approved"
                    group["anyApproved"] |= trace["reviewState"] == "approved"
                    group["anyProposed"] |= trace["reviewState"] == "proposed"
                    group["anyStale"] |= trace["reviewState"] == "stale"
                    if trace["reviewState"] != "stale" and not group["anyActive"]:
                        group["anyActive"] = True
                        if anchor and anchor["valid"]:
                            active_count += 1
                            prior = representatives.get(anchor["artifact"])
                            if prior is None or position(anchor) < position(prior):
                                representatives[anchor["artifact"]] = group["anchor"]
                    group["anyDirect"] |= owner == rid
                    group["anyIndirect"] |= owner != rid
                    if len(group["refs"]) < 20:
                        group["refs"].append(dict(ref=ref, t={"id": trace["id"],
                            "reviewState": trace["reviewState"]}, node={"id": node["id"]}))
        ancestor = self.records[rid].get("parent")
        seen = {rid}
        while ancestor and ancestor not in seen:
            seen.add(ancestor)
            for trace in self.impact_links.get(ancestor, ()):
                if trace["reviewState"] not in ("rejected", "stale") and trace["relation"] == "allocated_to":
                    allocate(trace, ancestor, True)
            ancestor = self.records.get(ancestor, {}).get("parent")
        targets = list(groups.values())
        return dict(direct=direct, indirect=indirect, targets=targets, _targetsByAnchor=groups,
                    activeCount=active_count, representatives=list(representatives.values()),
                    rtlLinkStates=rtl_states,
                    followAnchor=follow_anchor, previewAnchor=preview_anchor,
                    components=list(components.values()))

    def _review_text_index(self):
        with self.review_search_lock:
            if self.review_search_text is not None:
                return self.review_search_text
            future = self.review_text_build
            owner = future is None
            if owner:
                future = self.review_text_build = Future()
        if not owner:
            return future.result()
        try:
            result = {}
            for key in self.review_trace_ids:
                row = self.records[key]
                source, target = row["from"], row["to"]
                result[key] = " ".join((key, source["id"], source.get("fieldId", ""),
                    target["id"], target.get("fieldId", ""), row["relation"],
                    row.get("owner", ""), row.get("rationale", ""))).casefold()
        except BaseException as error:
            with self.review_search_lock:
                self.review_text_build = None
                future.set_exception(error)
            raise
        with self.review_search_lock:
            self.review_search_text = result
            self.review_text_build = None
            future.set_result(result)
        return result

    def _review_matches(self, needle, state, relation=None):
        def candidates():
            if relation == "implemented_by":
                return (self.implementation_review_ids if state == "all"
                        else self.implementation_review_ids_by_state.get(state, ()))
            return self.review_trace_ids if state == "all" else self.review_ids_by_state.get(state, ())
        if not needle:
            return candidates()
        key = (needle, state, relation)
        with self.review_search_lock:
            cached = self.review_search_cache.get(key)
            if cached is not None:
                self.review_search_cache.move_to_end(key)
                return cached
            future = self.review_search_builds.get(key)
            owner = future is None
            if owner:
                future = self.review_search_builds[key] = Future()
                # Refining a query only needs to scan the smallest known
                # superset in this exact snapshot, review state and relation.
                ids = candidates()
                for (text, prior_state, prior_relation), results in self.review_search_cache.items():
                    if (state == prior_state and relation == prior_relation
                            and len(results) < len(ids) and text in needle):
                        ids = results
        if not owner:
            return future.result()
        try:
            if ids:
                texts = self._review_text_index()
                result = tuple(ref for ref in ids if needle in texts[ref])
            else:
                result = ()
        except BaseException as error:
            with self.review_search_lock:
                self.review_search_builds.pop(key, None)
                future.set_exception(error)
            raise
        with self.review_search_lock:
            # A single broad query can exceed the entire cache budget.
            # Return its result to current waiters without retaining it.
            if len(result) + 1 <= 200_000:
                self.review_search_cache[key] = result
                self.review_search_weight += len(result) + 1
                while len(self.review_search_cache) > 16 or self.review_search_weight > 200_000:
                    _, removed = self.review_search_cache.popitem(last=False)
                    self.review_search_weight -= len(removed) + 1
            self.review_search_builds.pop(key, None)
            future.set_result(result)
        return result

    def review_trace_page(self, query="", state="proposed", start=0, size=20, relation=None):
        if (len(query) > 128 or state not in ("proposed", "reproposed", "deferred", "stale", "approved", "rejected", "invalid", "all")
                or relation not in (None, "implemented_by")
                or not 0 <= start <= 10**9 or not 1 <= size <= 100):
            raise ValueError("Invalid review page")
        ids = self._review_matches(query.casefold(), state, relation)
        matches = [{k: self.records[key].get(k) for k in
                    ("id", "from", "to", "relation", "reviewState", "owner", "rationale", "revision")}
                   for key in ids[start:start + size]]
        return {"items": matches, "total": len(ids), "start": start}

    def anchor_trace_page(self, anchor, start=0, size=20):
        if not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid anchor trace page")
        ids = self.traces_by_anchor.get(anchor, ())
        return {"total": len(ids), "start": start, "items": [
            {name: self.records[key][name] for name in ("id", "from", "to", "relation", "reviewState")}
            for key in ids[start:start + size]]}

    def reverse(self, anchor):
        direct, expandable = self.by_anchor.get(anchor, ((), ()))
        result = set(direct)
        for owner in expandable:
            result.update(self.by_pattern.get(owner, ()))
        return sorted(result)

    def reverse_auto_eligible(self, anchor, owner, source_ids):
        """Only source references or approved direct traces authorize a jump."""
        record = self.records.get(owner, {})
        if record.get('kind') != 'Requirement':
            return False
        if anchor in source_ids:
            return True
        return any(self.records[key].get('reviewState') == 'approved'
                   and self.records[key]['from']['id'] == owner
                   for key in self.traces_by_anchor.get(anchor, ()))

    def reverse_selection(self, artifact, first, column, last, end_column, start=0, size=20):
        """Page distinct owners across the entire source selection."""
        if not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid reverse page")
        key = ("selection", artifact, first, column, last, end_column)
        with self.reverse_lock:
            owners = self.reverse_cache.get(key)
            if owners is not None:
                self.reverse_cache.move_to_end(key)
            future = self.reverse_builds.get(key)
            builder = owners is None and future is None
            if builder:
                future = self.reverse_builds[key] = Future()
        if owners is None and not builder:
            owners = future.result()
        elif builder:
            result, expanded, source_sets = set(), set(), {}
            eligible = False
            def collect(anchor):
                nonlocal eligible
                direct, expandable = self.by_anchor.get(anchor, ((), ()))
                result.update(direct)
                if len(result) == 1 and not eligible:
                    owner = next(iter(result))
                    if owner in direct:
                        if owner not in source_sets:
                            source_sets[owner] = frozenset(self.records.get(owner, {}).get('sourceAnchors', ()))
                        eligible = self.reverse_auto_eligible(anchor, owner, source_sets[owner])
                for owner in expandable:
                    if owner not in expanded:
                        expanded.add(owner)
                        result.update(self.by_pattern.get(owner, ()))
            try:
                self.selection_page(artifact, first, column, last, end_column, collect=collect)
                owners = tuple(sorted(result)), eligible
            except BaseException as exc:
                with self.reverse_lock:
                    self.reverse_builds.pop(key, None)
                    future.set_exception(exc)
                raise
            with self.reverse_lock:
                self.reverse_cache[key] = owners
                self.reverse_cache.move_to_end(key)
                while len(self.reverse_cache) > 4:
                    self.reverse_cache.popitem(last=False)
                self.reverse_builds.pop(key, None)
                future.set_result(owners)
        owners, eligible = owners
        return dict(items=list(owners[start:start+size]), total=len(owners), start=start,
                    autoEligible=len(owners) == 1 and eligible)

    def reverse_selection_details(self, owner, artifact, first, column, last, end_column, start=0, size=20):
        """Explain one owner's matching source ranges without materializing every owner."""
        if (self.records.get(owner, {}).get('kind') != 'Requirement' or
                not 0 <= start <= 10**9 or not 1 <= size <= 100):
            raise ValueError('Invalid reverse detail page')
        source_ids = set(self.records[owner].get('sourceAnchors', ()))
        items, total = [], 0
        role_indexes = OrderedDict()
        role_weight = 0
        def emit(anchor_id, span, **match):
            nonlocal total
            if start <= total < start + size:
                items.append(dict(anchor=anchor_id, span=span, **match))
            total += 1
        def collect(anchor_id):
            nonlocal role_weight
            anchor = self.anchors.get(anchor_id, {})
            span = anchor.get('snapshot', {}).get('span')
            if anchor_id in source_ids:
                emit(anchor_id, span, via=anchor_id, relation='source', state='source', role=None, rationale=None)
            for trace_id in self.traces_by_anchor.get(anchor_id, ()):
                trace = self.records[trace_id]
                origin = trace['from']['id']
                if origin != owner and owner not in self.by_pattern.get(origin, ()):
                    continue
                cached = role_indexes.get(trace_id)
                if cached is None:
                    roles = defaultdict(list)
                    for ref in trace['anchors']:
                        values = roles[ref['anchorId']]
                        if ref.get('role') not in values:
                            values.append(ref.get('role'))
                    weight = len(trace['anchors']) + 1
                    role_indexes[trace_id] = (roles, weight)
                    role_weight += weight
                    while len(role_indexes) > 1 and (len(role_indexes) > 32 or role_weight > 200_000):
                        _, (_, removed) = role_indexes.popitem(last=False)
                        role_weight -= removed
                else:
                    role_indexes.move_to_end(trace_id)
                    roles = cached[0]
                for role in roles.get(anchor_id, ()):
                    emit(anchor_id, span, via=trace_id, relation=trace['relation'], state=trace['reviewState'],
                         role=role, rationale=trace.get('rationale'), indirect=origin != owner)
        self.selection_page(artifact, first, column, last, end_column, collect=collect)
        return dict(items=items, total=total, start=start, owner=owner)

    def _reverse_owners(self, key):
        """Build a canonical anchor union once per snapshot, even for concurrent readers."""
        with self.reverse_lock:
            cached = self.reverse_cache.get(key)
            if cached is not None:
                self.reverse_cache.move_to_end(key)
                return cached
            future = self.reverse_builds.get(key)
            owner = future is None
            if owner:
                future = self.reverse_builds[key] = Future()
        if not owner:
            return future.result()
        try:
            owners = ordered = None
            if len(key) == 1:
                direct, expandable = self.by_anchor.get(key[0], ((), ()))
                if not expandable:
                    if len(direct) * max(1, len(direct).bit_length()) > len(self.ids):
                        # A dense first page only needs the first `start+size`
                        # owners in catalog order. Keep the existing owner set
                        # and defer ordered materialization until a deep page
                        # actually requires scanning that far.
                        owners = direct
                    else:
                        ordered = tuple(sorted(direct))
            if ordered is None and owners is None:
                result = set()
                expanded = set()
                for anchor in key:
                    direct, expandable = self.by_anchor.get(anchor, ((), ()))
                    result.update(direct)
                    for owner in expandable:
                        if owner not in expanded:
                            result.update(self.by_pattern.get(owner, ()))
                            expanded.add(owner)
                # Scanning the sorted catalog wins for dense fan-out.
                if len(result) * max(1, len(result).bit_length()) > len(self.ids):
                    owners = result
                else:
                    ordered = tuple(sorted(result))
            value = owners if owners is not None else ordered
        except BaseException as exc:
            with self.reverse_lock:
                self.reverse_builds.pop(key, None)
                future.set_exception(exc)
            raise
        with self.reverse_lock:
            # A deep-page promotion may have finished while this union was
            # rebuilding after LRU eviction. Keep the stronger ordered result.
            promoted = self.reverse_cache.get(key)
            if isinstance(promoted, tuple):
                value = promoted
            self.reverse_cache[key] = value
            self.reverse_cache.move_to_end(key)
            while len(self.reverse_cache) > 4:
                self.reverse_cache.popitem(last=False)
            self.reverse_builds.pop(key, None)
            future.set_result(value)
        return value

    def _ordered_reverse(self, key, owners):
        """Materialize a dense union once when readers request deep pages."""
        with self.reverse_lock:
            cached = self.reverse_cache.get(key)
            if isinstance(cached, tuple):
                self.reverse_cache.move_to_end(key)
                return cached
            future = self.reverse_promotions.get(key)
            owner = future is None
            if owner:
                future = self.reverse_promotions[key] = Future()
        if not owner:
            return future.result()
        try:
            ordered = tuple(item for item in self.ids if item in owners)
        except BaseException as exc:
            with self.reverse_lock:
                self.reverse_promotions.pop(key, None)
                future.set_exception(exc)
            raise
        with self.reverse_lock:
            self.reverse_cache[key] = ordered
            self.reverse_cache.move_to_end(key)
            while len(self.reverse_cache) > 4:
                self.reverse_cache.popitem(last=False)
            self.reverse_promotions.pop(key, None)
            future.set_result(ordered)
        return ordered

    def _dense_reverse_page(self, key, owners, start, size):
        page_key = (key, start, size)
        with self.reverse_lock:
            cached = self.reverse_pages.get(page_key)
            if cached is not None:
                self.reverse_pages.move_to_end(page_key)
                return cached[0]
            future = self.reverse_page_builds.get(page_key)
            owner = future is None
            if owner:
                future = self.reverse_page_builds[page_key] = Future()
                # Resume from the closest retained page for this union.
                ordinal, catalog_pos = 0, 0
                for (other_key, other_start, _), entry in self.reverse_pages.items():
                    end = other_start + len(entry[0])
                    if other_key == key and ordinal < end <= start:
                        ordinal, catalog_pos = end, entry[2]
        if not owner:
            return future.result()
        try:
            skip, items, next_pos = start - ordinal, [], catalog_pos
            catalog = (enumerate(self.ids) if catalog_pos == 0 else
                       ((i, self.ids[i]) for i in range(catalog_pos, len(self.ids))))
            for position, item in catalog:
                next_pos = position + 1
                if item not in owners:
                    continue
                if skip:
                    skip -= 1
                    continue
                items.append(item)
                if len(items) == size:
                    break
            items = tuple(items)
        except BaseException as exc:
            with self.reverse_lock:
                self.reverse_page_builds.pop(page_key, None)
                future.set_exception(exc)
            raise
        with self.reverse_lock:
            self.reverse_pages[page_key] = (items, len(owners), next_pos)
            self.reverse_pages.move_to_end(page_key)
            while len(self.reverse_pages) > 32:
                self.reverse_pages.popitem(last=False)
            self.reverse_page_builds.pop(page_key, None)
            future.set_result(items)
        return items

    def reverse_many(self, anchors, *, start=0, size=100):
        if not isinstance(start, int) or not isinstance(size, int) or not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid reverse page")
        key = tuple(sorted(set(anchors)))
        page_key = (key, start, size)
        with self.reverse_lock:
            page = self.reverse_pages.get(page_key)
            if page is not None:
                self.reverse_pages.move_to_end(page_key)
                return {"items": list(page[0]), "total": page[1], "start": start}
        value = self._reverse_owners(key)
        owners = value if isinstance(value, set) else None
        ordered = value if owners is None else None
        if owners is not None:
            total = len(owners)
            if start >= total:
                return {"items": [], "total": total, "start": start}
            if start > 10_000:
                ordered = self._ordered_reverse(key, owners)
                return {"items": list(ordered[start:start + size]), "total": total, "start": start}
            return {"items": list(self._dense_reverse_page(key, owners, start, size)), "total": total, "start": start}
        return {"items": list(ordered[start:start + size]), "total": len(ordered), "start": start}
