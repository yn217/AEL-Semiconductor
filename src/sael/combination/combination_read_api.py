"""Read-only combination list/detail/aggregate routes (REM-019).

Routes are listed in contracts/api/openapi.json and dispatched outside api_read.py.
Canonical M2 records are used when registered; otherwise project-local previews serve as a legacy source.
"""
import base64
import hashlib
import hmac
import json
import re
from bisect import bisect_right
from collections import OrderedDict
from threading import Lock

RELATIONS = ("same_edge", "before", "during", "overlap", "interrupted_by")
ID = re.compile(r"[A-Z][A-Z0-9_-]{0,127}")
PROFILE = re.compile(r"[A-Za-z0-9_.-]+")
MAX_LIMIT = 200
SCAN_BUDGET = 2000
CASE_INDEX_MAX = 50_000
_CASE_CACHE_LOCK = Lock()

_ROUTES = (
    (re.compile(r"/api/v1/decision-tables"), "tables", {"cursor", "limit"}),
    (re.compile(r"/api/v1/decision-tables/([A-Za-z0-9_.-]+)/cases"), "cases", {"cursor", "limit", "state", "sort"}),
    (re.compile(r"/api/v1/decision-tables/([A-Za-z0-9_.-]+)/cases/([A-Za-z0-9_.-]+)"), "case", set()),
    (re.compile(r"/api/v1/operations"), "operations", {"cursor", "limit"}),
    (re.compile(r"/api/v1/interaction-cases"), "interactions",
     {"cursor", "limit", "operationA", "operationB", "relationKind"}),
    (re.compile(r"/api/v1/interaction-cases/([A-Za-z0-9_.-]+)"), "interaction", set()),
    (re.compile(r"/api/v1/interaction-matrix"), "matrix", {"cursor", "limit", "relationKind"}),
)


class Error(Exception):
    pass


def matches(path):
    return any(pattern.fullmatch(path) for pattern, _, _ in _ROUTES)


def _sign(view, body):
    return hmac.new(view.key, body.encode(), hashlib.sha256).hexdigest()


def _encode_cursor(view, payload):
    body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).decode()
    return f"{body}.{_sign(view, body)}"


def _decode_cursor(view, token, expected):
    body, _, signature = token.partition(".")
    if not token.isascii() or not hmac.compare_digest(_sign(view, body), signature):
        raise Error(400, "Invalid cursor")
    try:
        payload = json.loads(base64.urlsafe_b64decode(body.encode()))
    except ValueError:
        raise Error(400, "Invalid cursor")
    if {k: v for k, v in payload.items() if k not in ("g", "k")} != expected:
        raise Error(400, "Cursor does not match this query")
    return payload


class _Query:
    """Binds a cursor to endpoint, snapshot, profile, normalized filter/sort, and index generation."""
    def __init__(self, view, kind, filters, params, generation):
        self.view = view
        self.generation = generation
        self.binding = dict(e=kind, s=view.snapshot, p=view.model.profile, f=filters)
        self.limit = 100
        if "limit" in params:
            if not re.fullmatch(r"[1-9][0-9]{0,3}", params["limit"]) or int(params["limit"]) > MAX_LIMIT:
                raise Error(400, "limit must be 1..200")
            self.limit = int(params["limit"])
        self.last = None
        if "cursor" in params:
            payload = _decode_cursor(view, params["cursor"], self.binding)
            if payload["g"] != generation:
                raise Error(409, "Index generation changed; restart from the first page")
            self.last = payload["k"]

    def next(self, key):
        return None if key is None else _encode_cursor(self.view, dict(self.binding, g=self.generation, k=key))


def _page_by_key(query, keys):
    """keys: ascending, unique, sortable. Returns the page slice and next cursor token."""
    start = 0 if query.last is None else bisect_right(keys, query.last)
    chunk = keys[start:start + query.limit]
    more = start + len(chunk) < len(keys)
    return chunk, query.next(chunk[-1]) if more else None


def _preview_table(view):
    from combination_preview import _compile_preview
    from model_loader import safe_path
    from preview_file import read_preview
    raw, digest = read_preview(safe_path(view.model.root, "analysis/decision-table-preview.json"))
    table, preview, _ = _compile_preview(raw)
    if table["profileId"] != view.model.profile:
        raise ValueError("Decision preview profile differs")
    return table, preview, digest


def _sorted_keys(view, scope, generation, build):
    """Reuse ordered immutable keys across pages without retaining old snapshots."""
    key = scope, generation
    with _CASE_CACHE_LOCK:
        owner, cache = getattr(view, "_combination_sorted_keys", (None, None))
        if owner is not view.model:
            cache = OrderedDict()
            view._combination_sorted_keys = (view.model, cache)
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
    keys = build()
    with _CASE_CACHE_LOCK:
        cache[key] = keys
        cache.move_to_end(key)
        while len(cache) > 16:
            cache.popitem(last=False)
    return keys


def _canonical_records(view, kind):
    """Reuse indexes for the lifetime of a snapshot view."""
    import canonical_combination_read as canonical
    owner, cache = getattr(view, "_combination_records_cache", (None, {}))
    if owner is not view.model:
        cache = {}
        view._combination_records_cache = (view.model, cache)
    if kind not in cache:
        cache[kind] = canonical.records(view.model, kind)
    return cache[kind]


def _canonical_table(view, table_id):
    import canonical_combination_read as canonical
    if table_id not in _canonical_records(view, "DecisionTable"):
        return None
    owner, cache = getattr(view, "_combination_table_cache", (None, {}))
    if owner is not view.model:
        cache = {}
        view._combination_table_cache = (view.model, cache)
    if table_id not in cache:
        result = canonical.table(view.model, table_id)
        if result is None:
            return None
        cache[table_id] = result
    return cache[table_id]


def _tables(view, params):
    tables = _canonical_records(view, "DecisionTable")
    if tables:
        from model_loader import digest
        owner, generation = getattr(view, "_combination_tables_generation", (None, None))
        if owner is not view.model:
            generation = digest([tables, view.model.snapshot_id, view.model.reviews])
            view._combination_tables_generation = (view.model, generation)
        query = _Query(view, "tables", {}, params, generation)
        ids, token = _page_by_key(query, _sorted_keys(view, "tables", generation, lambda: sorted(tables)))
        return [tables[key] for key in ids], token
    table, preview, digest = _preview_table(view)
    query = _Query(view, "tables", {}, params, digest)
    ids, token = _page_by_key(query, [table["id"]])
    items = [dict(id=table["id"], title=table["title"], profileId=table["profileId"],
                  axisCount=len(table["axes"]), outputCount=len(table["outputs"]),
                  ruleCount=len(table["rules"]), totalCases=str(preview.total),
                  previewDigest=digest) for _ in ids]
    return items, token


def _require_table(view, table_id):
    if _canonical_records(view, "DecisionTable"):
        result = _canonical_table(view, table_id)
        if result is None:
            raise Error(404, "Unknown decision table")
        return result
    table, preview, digest = _preview_table(view)
    if table["id"] != table_id:
        raise Error(404, "Unknown decision table")
    return table, preview, digest


def _contract_cells(page):
    """Drop cell fields that the adopted OpenAPI cell schema does not declare."""
    fields = {"outputId", "matchedRuleIds", "unverifiedRuleIds", "specificationState", "gapKind",
              "expectationCandidates", "obligationRefs", "traceRefs", "evidenceRefs"}
    for row in page["rows"]:
        row.pop("classificationReview", None)
        row["cells"] = [{k: v for k, v in cell.items() if k in fields} for cell in row["cells"]]
    return page


def _decision_page(view, table, preview, generation, start, size, *, include_evidence=True):
    if table["id"] not in _canonical_records(view, "DecisionTable"):
        from combination_preview import decision_page
        page = decision_page(view.model, start, size, include_evidence=include_evidence)
        for row in page["rows"]:
            row.update(tableRef=table["id"], snapshotId=view.snapshot, profileId=view.model.profile)
        return _contract_cells(page)
    from combination_preview import related_links
    page = preview.page(start, size)
    from model_loader import digest
    for row in page["rows"]:
        row.update(tableRef=table["id"], snapshotId=view.snapshot, profileId=view.model.profile)
        row["evaluationDigest"] = digest([generation, row])
    if not include_evidence:
        return _contract_cells(dict(page, previewDigest=generation))
    ids = {a for row in page["rows"] for cell in row["cells"]
           for value in cell["expectationCandidates"] for a in value["sourceAnchorRefs"]}
    anchors = {a: dict(artifact=view.model.records[a]["artifact"], span=view.model.anchor_spans[a])
               for a in ids if a in view.model.resolved and a in view.model.anchor_spans}
    return _contract_cells(dict(page, anchors=anchors, relatedLinks=related_links(view.model, anchors),
                                previewDigest=generation))


def _case_generation(view, table, digest):
    if table["id"] in _canonical_records(view, "DecisionTable"):
        return digest
    from combination_preview import decision_review_context
    _, reviews = decision_review_context(view.model, table["id"], digest)
    return hashlib.sha256((digest + ":" + reviews).encode()).hexdigest()


def _check_case_page(view, table, digest, generation, page):
    actual = page.get("previewDigest")
    if table["id"] not in _canonical_records(view, "DecisionTable"):
        review = page.get("reviewDigest")
        actual = hashlib.sha256((str(actual) + ":" + str(review)).encode()).hexdigest()
    if actual != generation:
        raise Error(409, "Index generation changed; restart from the first page")


def _cases(view, table_id, params):
    table, preview, digest = _require_table(view, table_id)
    sort = params.get("sort", "ordinal")
    if sort not in ("ordinal", "id"):
        raise Error(400, "sort must be ordinal or id")
    state = params.get("state")
    if state not in (None, "defined", "undefined", "unknown", "conflict", "needs_review"):
        raise Error(400, "Invalid state filter")
    generation = _case_generation(view, table, digest)
    query = _Query(view, "cases:" + table_id, dict(state=state, sort=sort), params, generation)
    if sort == "id":
        return _cases_by_id(view, table, preview, query, state, digest)
    ordinal = 0
    if query.last is not None:
        ordinal = int(query.last) + 1
    items, scanned, diagnostics = [], 0, []
    while len(items) < query.limit and ordinal < preview.total and scanned < SCAN_BUDGET:
        size = min(100, SCAN_BUDGET - scanned, preview.total - ordinal)
        page = _decision_page(view, table, preview, digest, ordinal, size, include_evidence=False)
        _check_case_page(view, table, digest, query.generation, page)
        for index, row in enumerate(page["rows"]):
            position = ordinal + index
            if state is None or any(cell["specificationState"] == state for cell in row["cells"]):
                items.append(dict(row, ordinal=str(position)))
                _remember_case(view, digest, row["id"], position)
                if len(items) == query.limit:
                    ordinal = position + 1
                    break
        else:
            ordinal += len(page["rows"])
            scanned += len(page["rows"])
            continue
        break
    exhausted = ordinal >= preview.total
    if not exhausted and len(items) < query.limit:
        diagnostics.append(dict(ruleId="COMB-SCAN-BUDGET", severity="info", blocking=False,
                                message="Scan budget reached before the page filled; continue with nextCursor"))
    token = None if exhausted else query.next(str(ordinal - 1))
    total = str(preview.total) if state is None else None
    return dict(items=items, total=total, complete=token is None), token, diagnostics


def _cases_by_id(view, table, preview, query, state, digest):
    ordinals = _case_ordinals(view, preview, table, digest)
    keys = _sorted_keys(view, ("case-ids", table["id"]), digest, lambda: sorted(ordinals))
    position = 0 if query.last is None else bisect_right(keys, query.last)
    items, scanned, diagnostics = [], 0, []
    while position < len(keys) and len(items) < query.limit and scanned < SCAN_BUDGET:
        case_id = keys[position]
        page = _decision_page(view, table, preview, digest, ordinals[case_id], 1, include_evidence=False)
        _check_case_page(view, table, digest, query.generation, page)
        row = page["rows"][0]
        position += 1
        scanned += 1
        if state is None or any(cell["specificationState"] == state for cell in row["cells"]):
            items.append(dict(row, ordinal=str(ordinals[case_id])))
    exhausted = position >= len(keys)
    if not exhausted and len(items) < query.limit:
        diagnostics.append(dict(ruleId="COMB-SCAN-BUDGET", severity="info", blocking=False,
                                message="Scan budget reached before the page filled; continue with nextCursor"))
    token = None if exhausted else query.next(keys[position - 1])
    total = str(preview.total) if state is None else None
    return dict(items=items, total=total, complete=token is None), token, diagnostics


def _remember_case(view, digest, case_id, ordinal):
    """Keep listed cases addressable even when the full product exceeds the index limit."""
    key = (view.snapshot, digest, case_id)
    with _CASE_CACHE_LOCK:
        cache = getattr(view, "_listed_combination_cases", None)
        if cache is None:
            cache = view._listed_combination_cases = OrderedDict()
        cache[key] = ordinal
        cache.move_to_end(key)
        while len(cache) > CASE_INDEX_MAX:
            cache.popitem(last=False)


def _listed_case(view, digest, case_id):
    key = (view.snapshot, digest, case_id)
    with _CASE_CACHE_LOCK:
        cache = getattr(view, "_listed_combination_cases", {})
        ordinal = cache.get(key)
        if ordinal is not None:
            cache.move_to_end(key)
        return ordinal


def _case_ordinals(view, preview, table, digest):
    cache = getattr(view, "_combination_case_index", None)
    if cache and cache[0] == digest:
        return cache[1]
    if preview.total > CASE_INDEX_MAX:
        raise Error(503, "Case index is not generated for a table of this size")
    # Concurrent first requests share a build, without blocking other views
    # or the short lock used for listed-case cache operations.
    with _CASE_CACHE_LOCK:
        lock = getattr(view, "_combination_case_index_lock", None)
        if lock is None:
            lock = view._combination_case_index_lock = Lock()
    with lock:
        cache = getattr(view, "_combination_case_index", None)
        if cache and cache[0] == digest:
            return cache[1]
        # Sorting by ID needs identities only, without evaluating output cells.
        ids = {preview.case_identity_at(ordinal): ordinal for ordinal in range(preview.total)}
        view._combination_case_index = (digest, ids)
        return ids


def _case(view, table_id, case_id):
    table, preview, digest = _require_table(view, table_id)
    generation = _case_generation(view, table, digest)
    ordinal = _listed_case(view, digest, case_id)
    if ordinal is None:
        ordinal = _case_ordinals(view, preview, table, digest).get(case_id)
    if ordinal is None:
        raise Error(404, "Unknown decision case")
    page = _decision_page(view, table, preview, digest, ordinal, 1)
    _check_case_page(view, table, digest, generation, page)
    if not page["rows"] or page["rows"][0]["id"] != case_id:
        raise Error(409, "Index generation changed; reload")
    return dict(tableId=table_id, ordinal=str(ordinal), case=page["rows"][0], anchors=page["anchors"],
                relatedLinks=page["relatedLinks"], previewDigest=digest)


def _interaction(view):
    import canonical_combination_read as canonical
    owner, cached = getattr(view, "_canonical_interactions", (None, None))
    if owner is not view.model:
        cached = canonical.interactions(view.model)
        view._canonical_interactions = (view.model, cached)
    if cached is not None:
        return cached
    from interaction_preview import load_interaction
    data, cases, pairs, digest, indexes = load_interaction(view.model, indexed=True)
    return data, cases, pairs, digest, indexes


def _operations(view, params):
    data, _, _, digest, _ = _interaction(view)
    query = _Query(view, "operations", {}, params, digest)
    keys, token = _page_by_key(query, _sorted_keys(
        view, "operations", digest, lambda: sorted(data["operations"])))
    return [dict(data["operations"][key], id=key) for key in keys], token


def _interactions(view, params):
    data, cases, pairs, digest, indexes = _interaction(view)
    a, b, kind = params.get("operationA"), params.get("operationB"), params.get("relationKind")
    if (a is None) != (b is None):
        raise Error(400, "operationA and operationB must be given together")
    if kind is not None and kind not in RELATIONS:
        raise Error(400, "Invalid relationKind")
    if a is not None:
        if kind is None or not ID.fullmatch(a) or not ID.fullmatch(b):
            raise Error(400, "Pair filters need valid operation IDs and relationKind")
        for operation in (a, b):
            if operation not in data['operations']:
                if operation in view.model.records:
                    raise Error(422, "Pair reference is not an active operation")
                raise Error(404, "Unknown operation")
        if kind == "same_edge":
            a, b = sorted((a, b))
    query = _Query(view, "interactions", dict(a=a, b=b, kind=kind), params, digest)
    if a is not None:
        ids = list(pairs.get((kind, a, b), ()))
    elif kind is not None:
        ids = _sorted_keys(view, ("relation", kind), digest,
                           lambda: sorted({case for key, values in pairs.items()
                                           if key[0] == kind for case in values}))
    else:
        ids = list(indexes.case_ids)
    keys, token = _page_by_key(query, ids)
    return [cases[key] for key in keys], token


def _interaction_case(view, case_id):
    _, cases, _, _, _ = _interaction(view)
    if case_id not in cases:
        raise Error(404, "Unknown interaction case")
    return cases[case_id]


def _matrix_keys(view, pairs, digest, kind):
    """Cache the immutable relation index summary for the current snapshot."""
    with _CASE_CACHE_LOCK:
        owner, cache = getattr(view, "_matrix_keys_cache", (None, {}))
        if owner is view.model and (digest, kind) in cache:
            return cache[digest, kind]
    cells = sorted((left, right) for relation, left, right in pairs if relation == kind)
    keys = [list(cell) for cell in cells]
    count = len({case for left, right in cells for case in pairs[(kind, left, right)]})
    with _CASE_CACHE_LOCK:
        owner, cache = getattr(view, "_matrix_keys_cache", (None, {}))
        if owner is not view.model:
            cache = {}
            view._matrix_keys_cache = (view.model, cache)
        if len(cache) >= 8:
            cache.clear()
        cache[digest, kind] = (keys, count)
    return keys, count


def _matrix(view, params):
    from interaction_preview import _gap_index, GAP_GROUPS, case_status, case_plan
    data, cases, pairs, digest, indexes = _interaction(view)
    kind = params.get("relationKind")
    if kind not in RELATIONS:
        raise Error(400, "relationKind is required")
    query = _Query(view, "matrix", dict(kind=kind), params, digest)
    cells, unique_count = _matrix_keys(view, pairs, digest, kind)
    keys, token = _page_by_key(query, cells)
    page_cases = {case for left, right in keys for case in pairs[(kind, left, right)]}
    if data.get("canonical"):
        from canonical_combination_read import gap_codes, specification_anchors
        refs = {a for key in page_cases for item in cases[key]["expectations"]
                for a in item["expectation"]["sourceAnchorRefs"]}
        spec_anchors = specification_anchors(view.model, refs)
        gaps = {key: gap_codes(cases[key], spec_anchors) for key in page_cases}
    else:
        gaps = _gap_index(view.model, cases, pairs, digest)[0]
    plan_states = {key: case_plan(view.model, cases[key])[0]["state"] for key in page_cases}
    page = []
    for left, right in keys:
        ids = pairs[(kind, left, right)]
        groups = [{GAP_GROUPS.get(code, code) for code in gaps[case]} for case in ids]
        unplanned = str(sum(plan_states[case] != "planned" for case in ids))
        page.append(dict(operationA=left, operationB=right, caseCount=str(len(ids)),
                         undefinedCount=str(sum("undefined" in g for g in groups)),
                         conflictCount=str(sum("conflict" in g for g in groups)),
                         unknownCount=str(sum("unknown" in g for g in groups)) if data.get("canonical") else "0",
                         unplannedCount=unplanned))
    diagnostics = [] if data.get("canonical") else [dict(ruleId="COMB-MATRIX-UNDERIVED", severity="info",
        blocking=False, message="unknownCount is not derived by the preview and stays 0")]
    return dict(operationIds=indexes.operations, cells=page, uniqueCaseCount=str(unique_count),
                totalCells=str(len(cells)), complete=token is None), token, diagnostics


def get(view, path, params):
    """Return (status, body) in the same envelope and error format as api_read.View.get."""
    try:
        for pattern, name, allowed in _ROUTES:
            match = pattern.fullmatch(path)
            if match:
                break
        else:
            raise Error(404, "Unknown route")
        if set(params) - allowed - {"snapshot", "profile"}:
            raise Error(400, "Unknown query parameter")
        if not params.get("snapshot") or not params.get("profile") or not PROFILE.fullmatch(params["profile"]):
            raise Error(400, "snapshot and profile are required")
        if any("\x00" in value or not value for value in params.values()):
            raise Error(400, "Invalid query")
        if params["profile"] != view.model.profile or params["snapshot"] != view.snapshot:
            raise Error(409, "Snapshot/profile conflict")
        diagnostics, token = [], None
        try:
            if name == "tables":
                data, token = _tables(view, params)
            elif name == "cases":
                data, token, diagnostics = _cases(view, match.group(1), params)
            elif name == "case":
                data = _case(view, *match.groups())
            elif name == "operations":
                data, token = _operations(view, params)
            elif name == "interactions":
                data, token = _interactions(view, params)
            elif name == "interaction":
                data = _interaction_case(view, match.group(1))
            else:
                data, token, diagnostics = _matrix(view, params)
        except FileNotFoundError:
            raise Error(503, "Combination preview is not indexed")
        except (ValueError, KeyError, TypeError):
            raise Error(422, "Combination preview is invalid")
        kinds = ("DecisionTable",) if name in ("tables", "cases", "case") else ("OperationDefinition", "InteractionCase")
        if not any(_canonical_records(view, kind) for kind in kinds):
            diagnostics.append(dict(ruleId="COMB-PREVIEW-SOURCE", severity="info", blocking=False,
                                    message="Legacy preview source; canonical records are not registered"))
        return 200, dict(snapshotId=view.snapshot, profileId=view.model.profile, data=data,
                         diagnostics=diagnostics, nextCursor=token)
    except Error as exc:
        code, message = exc.args
        return code, dict(code=f"HTTP_{code}", message=message, diagnosticId=None,
                          retryable=code == 409, details={})
