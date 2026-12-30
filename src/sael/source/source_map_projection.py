"""Read-only source coverage map over the effective source ledger."""
from collections import OrderedDict
from array import array
from concurrent.futures import Future
import threading

import ai_task_planner as planner
import source_coverage_ledger as ledger
from reference_workbench import scope_binding
from source_coverage_map import target_type
from security_confidentiality import check_relative_path, open_checked

LAYERS = ("構造解析", "観点処理", "要求抽出", "根拠対応", "否定判定", "独立Pass",
          "人間承認", "参照解決", "仕様漏れ候補", "矛盾候補", "変更・STALE", "RTL・検証")
_cache = OrderedDict()
_lock = threading.Lock()
_pending = {}
FILTER_CACHE_BYTES = 16 * 1024 * 1024


def index(scope):
    token = planner.digest([scope.get("projectId"), scope_binding(scope), scope.get("storeVersion"),
                            scope.get("inventoryDigest"), scope.get("decompositionDigest"), "MAP-1"])
    with _lock:
        if token in _cache:
            _cache.move_to_end(token)
            return token, _cache[token][0]
        future = _pending.get(token)
        owner = future is None
        if owner:
            future = _pending[token] = Future()
    if not owner:
        return token, future.result()
    try:
        result = _build_index(scope)
        with _lock:
            _cache[token] = result
            while len(_cache) > 2:
                _cache.popitem(last=False)
            _pending.pop(token, None)
            future.set_result(result[0])
        return token, result[0]
    except BaseException as exc:
        with _lock:
            _pending.pop(token, None)
            future.set_exception(exc)
        raise


def _build_index(scope):
    view = ledger.current_view(scope)
    units = {u["unitRef"]: u for u in scope["units"]}
    entries = {e["entryId"]: e for e in scope["entries"]}
    rows = []
    for r in view["rows"]:
        e = entries[r["entryId"]]
        unit = units[r["unitRef"]]
        kind = e.get("kind")
        layers = {"L01": unit.get("decomposition", "UNKNOWN"), "L02": r["state"],
                  "L03": r["disposition"], "L04": "LINKED" if r["requirementRefs"] else "UNKNOWN",
                  "L05": r["disposition"] if r["disposition"] in ("NO_REQUIREMENT", "NOT_APPLICABLE") else "UNKNOWN",
                  "L07": r["review"], "L11": "STALE" if r["state"] == "STALE" else "UNKNOWN"}
        rows.append(dict(id=r["entryId"], sourceId=r["sourceId"], elementId=e.get("elementId"), unitRef=r["unitRef"],
                         targetType=target_type(kind),
                         position=e.get("sourcePosition"), locator=e.get("locator"), state=r["state"], disposition=r["disposition"],
                         review=r["review"], reasons=r["reasons"], requirements=r["requirementRefs"], layers=layers))
    covered_docs = {u["sourceId"] for u in scope["units"]}
    for u in scope["units"]:
        for element in u.get("displayElements", []):
            rows.append(dict(id=element["id"], sourceId=u["sourceId"], elementId=element.get("elementId"), unitRef=u["unitRef"],
                             targetType=target_type(element.get("kind")), locator=element.get("locator"), position=None,
                             state="UNKNOWN", disposition="UNKNOWN", review="PENDING", reasons=["STRUCTURE_ONLY"],
                             requirements=[], displayOnly=True, layers={"L01":"STRUCTURE_AVAILABLE"}))
        for region in u.get("unknownRegions", []):
            rid = "region:" + planner.digest([u["sourceId"], u["unitRef"], region["localId"]])
            rows.append(dict(id=rid, sourceId=u["sourceId"], unitRef=u["unitRef"], targetType="UNPARSED",
                             locator=region.get("locator"), position=None, state="UNPARSED", disposition="UNKNOWN",
                             review="PENDING", reasons=[region.get("reason") or "UNKNOWN_REGION"],
                             requirements=[], layers={"L01":"UNPARSED", "L02":"UNPARSED"}))
        if u.get("decomposition") != "COMPLETE":
            rows.append(dict(id="unit:"+u["unitRef"], sourceId=u["sourceId"], unitRef=u["unitRef"],
                             targetType="UNPARSED", locator=None, position=None, state="UNPARSED",
                             disposition="UNKNOWN", review="PENDING", reasons=["UNIT_NOT_DECOMPOSED"],
                             requirements=[], layers={"L01":u.get("decomposition","UNKNOWN"), "L02":"UNPARSED"}))
    for d in scope["documents"]:
        if d["sourceId"] not in covered_docs and d.get("expectedUnitCount") != 0:
            rows.append(dict(id="document:"+d["sourceId"], sourceId=d["sourceId"], unitRef=None,
                             targetType="DOCUMENT", locator=None, position=None, state="UNPARSED",
                             disposition="UNKNOWN", review="PENDING", reasons=["UNIT_SET_UNKNOWN"],
                             requirements=[], layers={"L01":"UNKNOWN","L02":"UNPARSED"}))
    positions = {}
    by_source = {}
    references = {}
    for i, row in enumerate(rows):
        for ref in (row["id"], row["sourceId"], row.get("unitRef")):
            if ref:
                positions.setdefault(ref, i)
        for ref in set([row["sourceId"], row.get("elementId"), row.get("unitRef"), *row["requirements"]]) - {None}:
            references.setdefault(ref, []).append(i)
        by_source.setdefault(row["sourceId"], []).append(row)
    positions.update({row["id"]: i for i, row in enumerate(rows)})
    metadata = dict(entries=entries, documents={d["sourceId"]: d for d in scope["documents"]},
                    denominator=ledger.denominator_summary(scope, view)[0])
    return rows, {r["id"]: r for r in rows}, positions, by_source, OrderedDict(), references, metadata


def source_element(scope, token, entry_id):
    current, rows = index(scope)
    if current != token: raise ValueError("map snapshot changed")
    with _lock:
        cached = _cache.get(current)
        row = cached[1].get(entry_id) if cached else None
    if cached is None:
        row = next((r for r in rows if r["id"] == entry_id), None)
    if not row: raise KeyError("map element unavailable")
    doc = (cached[6]["documents"].get(row["sourceId"]) if cached else
           next((d for d in scope["documents"] if d["sourceId"] == row["sourceId"]), None))
    return row, doc


def _metadata(scope, token):
    current, _ = index(scope)
    if current != token:
        raise ValueError("map snapshot changed")
    with _lock:
        cached = _cache.get(current)
        if cached is None:
            raise ValueError("map snapshot evicted; retry")
        metadata = cached[6]
    return metadata, metadata["denominator"]


def obligations(root, scope, token, entry_id):
    """Read the selected occurrence's current perspective obligations without creating work."""
    import json
    import sqlite3
    import extraction_perspectives as model
    from security_confidentiality import check_relative_path

    row, _ = source_element(scope, token, entry_id)
    metadata, denominator = _metadata(scope, token)
    entry = metadata["entries"].get(entry_id)
    if entry and entry.get("processingRole") != "PRIMARY":
        entry = None
    if not entry or not entry.get("occurrenceId"):
        return dict(mapSnapshotId=token, entryId=entry_id, available=False, reason="NO_PRIMARY_OCCURRENCE")
    library = model.common_library()
    db = None
    results = {}
    version = (0, None)
    path = check_relative_path(root, ".sael/coverage/perspectives.sqlite3")
    for suffix in ("-wal", "-shm", "-journal"):
        check_relative_path(root, ".sael/coverage/perspectives.sqlite3" + suffix)
    try:
        if path.exists():
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            db.execute("BEGIN")
            key = (scope["coverageScopeId"], scope["generation"])
            selected = db.execute("SELECT digest,body FROM selections JOIN libraries USING(scope,generation,digest) "
                                  "WHERE scope=? AND generation=?", key).fetchone()
            if selected:
                library = json.loads(selected[1])
                model.validate_library(library)
                if model.library_digest(library) != selected[0]:
                    raise ValueError("perspective library changed")
            digest = model.library_digest(library)
            version = db.execute("SELECT COUNT(*),MAX(rowid) FROM results WHERE scope=? AND generation=? AND library=?",
                                 (*key, digest)).fetchone()
            query = """SELECT r.perspective,r.revision,r.body FROM results r JOIN
                (SELECT perspective,revision,MAX(attempt) AS attempt FROM results
                 WHERE scope=? AND generation=? AND library=? AND occurrence=?
                 GROUP BY perspective,revision) latest USING(perspective,revision,attempt)
                WHERE r.scope=? AND r.generation=? AND r.library=? AND r.occurrence=?"""
            occurrence = entry["occurrenceId"]
            for pid, revision, body in db.execute(query, (*key, digest, occurrence, *key, digest, occurrence)):
                results[(pid, revision)] = json.loads(body)
    finally:
        if db:
            db.close()
    perspectives = []
    for p in model.active_perspectives(library):
        result = results.get((p["perspectiveId"], p["revision"]))
        perspectives.append(dict(id=p["perspectiveId"], revision=p["revision"], name=p["name"],
                                 question=p["question"], result=result))
    processed = sum(bool(p["result"] and p["result"].get("processingState") == "COMPLETE"
                         and not p["result"].get("truncated")) for p in perspectives)
    approved = sum(bool(p["result"] and p["result"].get("processingState") == "COMPLETE"
                        and not p["result"].get("truncated") and p["result"].get("reviewState") == "APPROVED")
                   for p in perspectives)
    return dict(mapSnapshotId=token, entryId=row["id"], occurrenceId=entry["occurrenceId"], available=True,
                perspectiveSnapshotId=planner.digest([token, model.library_digest(library), version]),
                denominatorState=denominator,
                expectedCount=len(perspectives), processedCount=processed, approvedCount=approved,
                perspectives=perspectives)


def original_pdf(root, scope, token, entry_id):
    import hashlib
    from document_source import MAX_DOCUMENT
    row, doc = source_element(scope, token, entry_id)
    locator = row.get("locator") or {}
    if (not doc or not doc.get("sha256") or not doc.get("relativePath", "").lower().endswith(".pdf")
            or type(locator.get("page")) is not int or locator["page"] < 1):
        raise ValueError("registered PDF page required")
    with open_checked(root, doc["relativePath"]) as stream:
        data = stream.read(MAX_DOCUMENT + 1)
    if len(data) > MAX_DOCUMENT or hashlib.sha256(data).hexdigest() != doc["sha256"]:
        raise ValueError("source revision changed or exceeds viewer limit")
    return data


def pdf_preview(root, scope, token, entry_id):
    """Render only the selected verified original page; never infer a missing box."""
    import base64
    import math
    from sael.core.pdf_page_preview import render_page_geometry
    from sael.source.source_coverage_map import page_matrix, bbox_to_viewport

    row, _ = source_element(scope, token, entry_id)
    locator = row.get("locator") or {}
    data = original_pdf(root, scope, token, entry_id)
    image, geometry = render_page_geometry(data, locator["page"])
    overlay = None
    box = locator.get("bbox")
    if (locator.get("kind") == "PDF_BBOX" and locator.get("coordinateSystem") == "PDF_BOTTOM_LEFT"
            and isinstance(box, (list, tuple)) and len(box) == 4
            and all(type(v) in (int, float) and math.isfinite(v) for v in box)):
        x0, y0, x1, y1 = geometry["pageBox"]
        if x0 <= box[0] < box[2] <= x1 and y0 <= box[1] < box[3] <= y1:
            matrix = page_matrix(geometry["pageBox"], geometry["rotation"], 1, 1)
            width, height = (x1 - x0, y1 - y0) if geometry["rotation"] in (0, 180) else (y1 - y0, x1 - x0)
            a, b, c, d = bbox_to_viewport(matrix, box)
            overlay = [a / width, b / height, c / width, d / height]
    return dict(page=locator["page"], image=base64.b64encode(image).decode("ascii"),
                overlay=overlay, geometry=geometry)


def original_window(root, scope, token, entry_id):
    row, doc = source_element(scope, token, entry_id)
    locator = row.get("locator") or {}
    if (doc and doc.get("sha256") and doc.get("relativePath", "").lower().endswith(".pdf")
            and type(locator.get("page")) is int and locator["page"] > 0):
        return dict(available=False, locator=locator, reason="NATIVE_PDF_AVAILABLE")
    if locator.get("kind") != "markdown":
        return dict(available=False, locator=locator, reason="SOURCE_VIEW_UNAVAILABLE")
    if not doc or not doc.get("sha256") or not doc.get("relativePath"):
        raise ValueError("source revision unavailable")
    first, last = locator.get("startLine"), locator.get("endLine")
    if type(first) is not int or type(last) is not int or first < 1 or last < first:
        raise ValueError("invalid source locator")
    path = check_relative_path(root, doc["relativePath"])
    import source_index
    source = source_index.open_source(path)
    if source.hash != doc["sha256"] or first > source.lines:
        raise ValueError("source revision changed")
    start = max(1, first - 3)
    size = min(source_index.PAGE, last - start + 4)
    lines = source.read(start, size)
    return dict(available=True, locator=locator, firstLine=start, lines=lines, truncated=last >= start+len(lines))


def locate(scope, reference, limit=50, offset=0, token=None):
    """Find every primary source row linked to an ID, including extraction requirement refs.

    Location offsets address the result list. Each result's offset addresses the unfiltered map.
    An exact entry ID takes precedence over links with the same spelling.
    """
    if (not isinstance(reference, str) or not reference or type(offset) is not int or offset < 0
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("invalid reference")
    current, rows = index(scope)
    if token and token != current:
        raise ValueError("map snapshot changed")
    with _lock:
        cached = _cache.get(current)
        exact = cached[1].get(reference) if cached else None
        exact_index = cached[2].get(reference) if exact is not None else None
        indices = cached[5].get(reference, []) if cached else None
    if cached is None:
        exact_index = next((i for i, r in enumerate(rows) if r["id"] == reference), None)
        indices = [i for i, r in enumerate(rows)
                   if reference in (r["sourceId"], r.get("elementId"), r["unitRef"], *r["requirements"])]
    if exact_index is not None:
        indices = [exact_index]
    if not indices:
        raise KeyError("source reference unavailable")
    locations = [dict(entryId=rows[i]["id"], sourceId=rows[i]["sourceId"], unitRef=rows[i]["unitRef"],
                      offset=(i // limit) * limit) for i in indices[offset:offset + limit]]
    first = locations[0] if locations else None
    return dict(mapSnapshotId=current, entryId=first["entryId"] if first else None,
                offset=first["offset"] if first else None, locations=locations, total=len(indices),
                nextOffset=offset + limit if offset + limit < len(indices) else None)


def document_catalog(scope, token=None, query="", offset=0, limit=100):
    """Page document choices without sending the complete source inventory."""
    if not isinstance(query, str) or len(query) > 128 or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("invalid document catalog query")
    current, _ = index(scope)
    if token and token != current:
        raise ValueError("map snapshot changed")
    needle = query.casefold()
    docs, total = [], 0
    for doc in scope["documents"]:
        if needle and needle not in doc["sourceId"].casefold():
            continue
        if offset <= total < offset + limit:
            docs.append(dict(id=doc["sourceId"], registration=doc.get("registration")))
        total += 1
    return dict(mapSnapshotId=current, documents=docs, documentTotal=total,
                documentNext=offset + limit if offset + limit < total else None)


def page(scope, token=None, source=None, layer="L02", state=None, offset=0, limit=50, include_catalog=True):
    if layer not in {f"L{i:02}" for i in range(1, 13)} or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("invalid map query")
    current, rows = index(scope)
    if token and token != current:
        raise ValueError("map snapshot changed")
    key = (source, layer, state)
    with _lock:
        cached = _cache.get(current)
        filtered = cached[4].get(key) if cached and state else None
        if filtered is not None:
            cached[4].move_to_end(key)
        candidates = cached[3].get(source, []) if cached and source else rows
    if source and cached is None:
        candidates = [r for r in rows if r["sourceId"] == source]
    if state and filtered is None:
        # Cache compact positions rather than another list of full row references
        # for each layer/filter. Pages still resolve against this snapshot's rows.
        filtered = array('Q', (i for i, r in enumerate(candidates) if r["layers"].get(layer, "UNKNOWN") == state))
        with _lock:
            cached = _cache.get(current)
            if cached and filtered.itemsize * len(filtered) <= FILTER_CACHE_BYTES:
                cached[4][key] = filtered
                cached[4].move_to_end(key)
                while (len(cached[4]) > 8 or
                       sum(v.itemsize * len(v) for v in cached[4].values()) > FILTER_CACHE_BYTES):
                    cached[4].popitem(last=False)
    total = len(filtered) if state else len(candidates)
    items = ([candidates[i] for i in filtered[offset:offset + limit]] if state
             else candidates[offset:offset + limit])
    result = dict(mapSnapshotId=current, scopeId=scope["coverageScopeId"], generation=scope["generation"],
                  items=items, total=total, nextOffset=offset+limit if offset+limit < total else None)
    if include_catalog:
        result.update(documents=[dict(id=d["sourceId"], registration=d.get("registration")) for d in scope["documents"]],
                      layers=[dict(id=f"L{i:02}", name=n) for i, n in enumerate(LAYERS, 1)])
    return result
