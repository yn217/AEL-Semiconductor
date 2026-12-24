"""WorkspaceState candidate contract (docs/77 6.2). Pure validation; no I/O.

Candidate only: nothing here fixes a formal schema. Values the spec does not
define (e.g. history limits, accepted layoutMode names beyond split/single)
are not invented; unknown input is dropped with a diagnostic.
"""
import copy

FORMAT_VERSION = 1
FIELDS = ("formatVersion", "projectId", "context", "layoutMode", "paneRatios", "panes",
          "navigatorState", "drawerState", "filters", "history", "updatedAt")
VIEW_STATE_FIELDS = ("anchor", "scroll", "cursor", "fold", "search")
LAYOUT_MODES = ("split", "single")
FORBIDDEN_KEYS = frozenset(k.lower() for k in (
    "apiKey", "api_key", "secret", "token", "password", "text", "body", "source", "content", "rtlText", "specText"))


def default_state(project_id):
    return {"formatVersion": FORMAT_VERSION, "projectId": project_id, "context": {},
            "layoutMode": "split", "paneRatios": [45, 55], "panes": [],
            "navigatorState": {"open": True, "width": 240}, "drawerState": {"open": False},
            "filters": {}, "history": [], "updatedAt": None}


def _forbidden_paths(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else str(key)
            if str(key).lower() in FORBIDDEN_KEYS:
                yield here
            else:
                yield from _forbidden_paths(item, here)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from _forbidden_paths(item, f"{path}[{i}]")


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def restore_workspace(raw, project_id, available_snapshots, current_snapshot):
    """Return (state, diagnostics). Never raises on bad input.

    Corrupt state -> defaults + diagnostic. Another project's state is never
    restored. Tabs whose snapshot is gone become unavailable with an explicit
    switch offer to current_snapshot (never switched silently).
    """
    diagnostics = []
    default = default_state(project_id)
    if not isinstance(raw, dict):
        return default, [{"code": "corrupt", "message": "WorkspaceState is not an object; defaults applied"}]
    if raw.get("projectId") != project_id:
        return default, [{"code": "project-mismatch",
                          "message": "state belongs to a different project; not restored"}]
    if raw.get("formatVersion") != FORMAT_VERSION:
        return default, [{"code": "format-version", "message": "unsupported formatVersion; defaults applied"}]
    missing = [f for f in FIELDS if f not in raw]
    if missing:
        return default, [{"code": "corrupt", "message": "missing fields: " + ",".join(missing)}]
    forbidden = list(_forbidden_paths(raw))
    if forbidden:
        return default, [{"code": "forbidden-content",
                          "message": "spec/RTL text or secret keys must not be stored: " + ",".join(forbidden)}]

    state = copy.deepcopy(default)
    state["updatedAt"] = raw["updatedAt"] if isinstance(raw["updatedAt"], str) else None
    if raw["updatedAt"] is not None and state["updatedAt"] is None:
        diagnostics.append({"code": "field", "field": "updatedAt", "message": "invalid; ignored"})
    for field in ("context", "filters"):
        if isinstance(raw[field], dict):
            state[field] = copy.deepcopy(raw[field])
        else:
            diagnostics.append({"code": "field", "field": field, "message": "invalid; default applied"})
    if raw["layoutMode"] in LAYOUT_MODES:
        state["layoutMode"] = raw["layoutMode"]
    else:
        diagnostics.append({"code": "field", "field": "layoutMode", "message": "unknown; default applied"})
    ratios = raw["paneRatios"]
    if (isinstance(ratios, list) and len(ratios) == 2 and all(_is_number(r) and r > 0 for r in ratios)
            and abs(sum(ratios) - 100) < 1e-6):
        state["paneRatios"] = list(ratios)
    else:
        diagnostics.append({"code": "field", "field": "paneRatios", "message": "invalid; default 45:55 applied"})
    nav = raw["navigatorState"]
    if isinstance(nav, dict) and isinstance(nav.get("open"), bool) and _is_number(nav.get("width")):
        state["navigatorState"] = {"open": nav["open"], "width": min(360, max(180, nav["width"]))}
    else:
        diagnostics.append({"code": "field", "field": "navigatorState", "message": "invalid; default applied"})
    drawer = raw["drawerState"]
    if isinstance(drawer, dict) and isinstance(drawer.get("open"), bool):
        item = {"open": drawer["open"]}
        if _is_number(drawer.get("height")):
            item["height"] = min(480, max(120, drawer["height"]))
        state["drawerState"] = item
    else:
        diagnostics.append({"code": "field", "field": "drawerState", "message": "invalid; default applied"})
    if isinstance(raw["history"], list):
        state["history"] = copy.deepcopy(raw["history"])
    else:
        diagnostics.append({"code": "field", "field": "history", "message": "invalid; default applied"})

    if not isinstance(raw["panes"], list):
        diagnostics.append({"code": "field", "field": "panes", "message": "invalid; default applied"})
        return state, diagnostics
    for i, pane in enumerate(raw["panes"]):
        if not isinstance(pane, dict) or not isinstance(pane.get("id"), str) or not isinstance(pane.get("tabs"), list):
            diagnostics.append({"code": "pane", "index": i, "message": "invalid pane dropped"})
            continue
        tabs = []
        for j, tab in enumerate(pane["tabs"]):
            if not isinstance(tab, dict) or not isinstance(tab.get("id"), str):
                diagnostics.append({"code": "tab", "pane": pane["id"], "index": j, "message": "invalid tab dropped"})
                continue
            view = tab.get("viewState", {})
            if not isinstance(view, dict):
                diagnostics.append({"code": "tab", "pane": pane["id"], "index": j, "message": "viewState reset"})
                view = {}
            entry = {"id": tab["id"], "snapshotId": tab.get("snapshotId"),
                     "viewState": {k: view[k] for k in VIEW_STATE_FIELDS if k in view}}
            if entry["snapshotId"] in available_snapshots:
                entry["status"] = "ready"
            else:
                entry["status"] = "unavailable"
                entry["switchToCurrent"] = {"snapshotId": current_snapshot, "requiresExplicitAction": True}
                diagnostics.append({"code": "snapshot-unavailable", "tab": tab["id"],
                                    "message": "snapshot no longer exists; explicit switch to current offered"})
            tabs.append(entry)
        state["panes"].append({"id": pane["id"], "tabs": tabs})
    return state, diagnostics
