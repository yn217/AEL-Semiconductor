"""WorkspaceState candidate contract (docs/77 6.2). Pure validation; no I/O.

Candidate only: nothing here fixes a formal schema. Values the spec does not
define (e.g. history limits, accepted layoutMode names beyond split/single)
are not invented; unknown input is dropped with a diagnostic.
"""
import copy
import re

FORMAT_VERSION = 1
FIELDS = ("formatVersion", "projectId", "context", "layoutMode", "paneRatios", "panes",
          "navigatorState", "drawerState", "filters", "history", "updatedAt")
VIEW_STATE_FIELDS = ("anchor", "scroll", "cursor", "fold", "search")
LAYOUT_MODES = ("split", "single", "stacked")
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


def _id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,199}", value) is not None


def _view_state(view):
    """Keep navigation metadata only. Never copy arbitrary nested content."""
    if not isinstance(view, dict):
        return {}
    out = {}
    if _id(view.get("anchor")):
        out["anchor"] = view["anchor"]
    for key in ("scroll", "cursor"):
        value = view.get(key)
        if _is_number(value) and value >= 0:
            out[key] = value
        elif isinstance(value, dict):
            out[key] = {k: v for k, v in value.items()
                        if k in ("top", "left", "line", "column") and _is_number(v) and v >= 0}
    if isinstance(view.get("fold"), list):
        out["fold"] = [v for v in view["fold"] if _id(v)]
    # Retain short search identifiers. Free-form searches may contain source
    # text or credentials, so retain only their active state.
    search = view.get("search")
    if isinstance(search, dict):
        out["search"] = {k: v for k, v in search.items()
                         if (k == "active" and isinstance(v, bool))
                         or (k == "matchIndex" and isinstance(v, int) and not isinstance(v, bool) and v >= 0)}
    elif isinstance(search, str):
        out["search"] = search if re.fullmatch(r"[A-Za-z0-9_]{1,16}", search) else {"active": bool(search)}
    return out


def _metadata(value, keys):
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if k in keys and (v is None or isinstance(v, bool) or _id(v))}


def restore_workspace(raw, project_id, available_snapshots, current_snapshot, current_profile=None):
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
    if type(raw.get("formatVersion")) is not int or raw["formatVersion"] != FORMAT_VERSION:
        return default, [{"code": "format-version", "message": "unsupported formatVersion; defaults applied"}]
    context = raw.get("context")
    if isinstance(context, dict) and current_profile is not None and context.get("profileId") not in (None, current_profile):
        return default, [{"code": "profile-mismatch", "message": "state belongs to a different profile; not restored"}]
    if isinstance(context, dict) and context.get("projectId") not in (None, project_id):
        return default, [{"code": "project-mismatch", "message": "context belongs to a different project; not restored"}]
    missing = [f for f in FIELDS if f not in raw]
    if missing:
        return default, [{"code": "corrupt", "message": "missing fields: " + ",".join(missing)}]
    forbidden = list(_forbidden_paths(raw))
    if forbidden:
        return default, [{"code": "forbidden-content",
                          "message": "spec/RTL text or secret keys must not be stored: " + ",".join(forbidden)}]

    state = copy.deepcopy(default)
    stamp = raw["updatedAt"]
    state["updatedAt"] = stamp if isinstance(stamp, str) and re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z", stamp) else None
    if raw["updatedAt"] is not None and state["updatedAt"] is None:
        diagnostics.append({"code": "field", "field": "updatedAt", "message": "invalid; ignored"})
    for field in ("context", "filters"):
        if isinstance(raw[field], dict):
            keys = (("projectId", "snapshotId", "profileId", "instanceId", "instancePath")
                    if field == "context" else
                    ("kind", "status", "profileId", "scopeId", "includeUnresolved",
                     "rightKind", "selectionId", "follow", "pinned"))
            state[field] = _metadata(raw[field], keys)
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
        state["history"] = [v if _id(v) else _metadata(v, ("id", "artifactId", "anchorId", "snapshotId",
                                                        "profileId", "instanceId", "selectionId"))
                            for v in raw["history"] if _id(v) or isinstance(v, dict)]
    else:
        diagnostics.append({"code": "field", "field": "history", "message": "invalid; default applied"})

    if not isinstance(raw["panes"], list):
        diagnostics.append({"code": "field", "field": "panes", "message": "invalid; default applied"})
        return state, diagnostics
    for i, pane in enumerate(raw["panes"]):
        if not isinstance(pane, dict) or not _id(pane.get("id")) or not isinstance(pane.get("tabs"), list):
            diagnostics.append({"code": "pane", "index": i, "message": "invalid pane dropped"})
            continue
        tabs = []
        for j, tab in enumerate(pane["tabs"]):
            if not isinstance(tab, dict) or not _id(tab.get("id")):
                diagnostics.append({"code": "tab", "pane": pane["id"], "index": j, "message": "invalid tab dropped"})
                continue
            view = tab.get("viewState", {})
            if not isinstance(view, dict):
                diagnostics.append({"code": "tab", "pane": pane["id"], "index": j, "message": "viewState reset"})
                view = {}
            snapshot = tab.get("snapshotId")
            entry = {"id": tab["id"], "snapshotId": snapshot if _id(snapshot) else None,
                     "viewState": _view_state(view)}
            profile = tab.get("profileId")
            if _id(profile):
                entry["profileId"] = profile
            if (_id(snapshot) and snapshot in available_snapshots
                    and (current_profile is None or profile is None or profile == current_profile)):
                entry["status"] = "ready"
            else:
                entry["status"] = "unavailable"
                entry["switchToCurrent"] = {"snapshotId": current_snapshot, "requiresExplicitAction": True}
                diagnostics.append({"code": "snapshot-unavailable", "tab": tab["id"],
                                    "message": "snapshot no longer exists; explicit switch to current offered"})
            tabs.append(entry)
        restored = {"id": pane["id"], "tabs": tabs}
        if _id(pane.get("activeTab")) and any(t["id"] == pane["activeTab"] for t in tabs):
            restored["activeTab"] = pane["activeTab"]
        state["panes"].append(restored)
    return state, diagnostics


def switch_tab_to_current(tab, current_snapshot, current_profile, *, confirmed=False):
    """Create an explicitly requested replacement. The saved tab stays unchanged."""
    if not confirmed or not isinstance(tab, dict) or not _id(current_snapshot) or not _id(current_profile):
        return None
    if tab.get("status") != "unavailable" or not _id(tab.get("id")):
        return None
    return {"id": tab["id"], "snapshotId": current_snapshot, "profileId": current_profile,
            "viewState": {}, "status": "ready"}
