"""Read-only source coverage map over the effective source ledger."""
from collections import OrderedDict
import threading

import ai_task_planner as planner
import source_coverage_ledger as ledger
from reference_workbench import scope_binding
from source_coverage_map import TARGET_TYPES

LAYERS = ("構造解析", "観点処理", "要求抽出", "根拠対応", "否定判定", "独立Pass",
          "人間承認", "参照解決", "仕様漏れ候補", "矛盾候補", "変更・STALE", "RTL・検証")
_cache = OrderedDict()
_lock = threading.Lock()


def index(scope):
    token = planner.digest([scope.get("projectId"), scope_binding(scope), scope.get("storeVersion"),
                            scope.get("inventoryDigest"), scope.get("decompositionDigest"), "MAP-1"])
    with _lock:
        if token in _cache:
            _cache.move_to_end(token)
            return token, _cache[token]
    view = ledger.current_view(scope)
    units = {u["unitRef"]: u for u in scope["units"]}
    entries = {e["entryId"]: e for e in scope["entries"]}
    rows = []
    for r in view["rows"]:
        e = entries[r["entryId"]]
        unit = units[r["unitRef"]]
        kind = e.get("kind") or unit.get("kind")
        layers = {"L01": unit.get("decomposition", "UNKNOWN"), "L02": r["state"],
                  "L03": r["disposition"], "L04": "LINKED" if r["requirementRefs"] else "UNKNOWN",
                  "L05": r["disposition"] if r["disposition"] in ("NO_REQUIREMENT", "NOT_APPLICABLE") else "UNKNOWN",
                  "L07": r["review"], "L11": "STALE" if r["state"] == "STALE" else "UNKNOWN"}
        rows.append(dict(id=r["entryId"], sourceId=r["sourceId"], unitRef=r["unitRef"],
                         targetType=kind if kind in TARGET_TYPES else None,
                         position=e.get("sourcePosition"), state=r["state"], disposition=r["disposition"],
                         review=r["review"], reasons=r["reasons"], requirements=r["requirementRefs"], layers=layers))
    with _lock:
        _cache[token] = rows
        while len(_cache) > 2:
            _cache.popitem(last=False)
    return token, rows


def page(scope, token=None, source=None, layer="L02", state=None, offset=0, limit=50):
    if layer not in {f"L{i:02}" for i in range(1, 13)} or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("invalid map query")
    current, rows = index(scope)
    if token and token != current:
        raise ValueError("map snapshot changed")
    filtered = (r for r in rows if (not source or r["sourceId"] == source)
                and (not state or r["layers"].get(layer, "UNKNOWN") == state))
    items, total = [], 0
    for row in filtered:
        if offset <= total < offset + limit:
            items.append(row)
        total += 1
    return dict(mapSnapshotId=current, scopeId=scope["coverageScopeId"], generation=scope["generation"],
                documents=[dict(id=d["sourceId"], registration=d.get("registration")) for d in scope["documents"]],
                layers=[dict(id=f"L{i:02}", name=n) for i, n in enumerate(LAYERS, 1)],
                items=items, total=total, nextOffset=offset+limit if offset+limit < total else None)
