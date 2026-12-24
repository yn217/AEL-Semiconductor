"""Workspace/Pane/Tab state contract of docs/70 6.1 (types and checks only)."""

LAYOUT_MODES = ("two", "three", "maximized")
FOLLOW_MODES = ("on", "off")
WORKSPACE_FIELDS = ("context", "panes", "activePaneId", "layoutMode", "history", "historyIndex", "selection", "contextEpoch")
VIEW_KINDS = ("spec_document", "spec_requirement", "sv_source", "pattern_list", "pattern_detail", "evidence", "matrix", "diagram", "timing", "diff")
TAB_KEY_FIELDS = ("artifactId", "viewKind", "snapshotId", "profileId")


def _text(value):
    return isinstance(value, str) and value != ""


def tab_key(tab):
    missing = [f for f in TAB_KEY_FIELDS if not _text(tab.get(f))]
    if missing:
        raise ValueError("TabKey fields missing: " + ",".join(missing))
    key = tuple(tab[f] for f in TAB_KEY_FIELDS)
    if tab.get("instanceRef") is not None:
        if not _text(tab["instanceRef"]):
            raise ValueError("instanceRef must be a non-empty string")
        key += (tab["instanceRef"],)
    return key


def validate_workspace(ws, milestone="M2"):
    """Return a list of error strings; empty means the structure is valid."""
    errors = []
    if not isinstance(ws, dict):
        return ["workspace must be an object"]
    errors += ["missing field: " + f for f in WORKSPACE_FIELDS if f not in ws]
    if errors:
        return errors
    mode = ws["layoutMode"]
    if mode not in LAYOUT_MODES:
        errors.append("layoutMode must be one of " + "/".join(LAYOUT_MODES))
    elif mode == "three" and milestone != "M3":
        errors.append("layoutMode=three is M3")
    epoch = ws["contextEpoch"]
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        errors.append("contextEpoch must be a non-negative integer")
    if not isinstance(ws["context"], dict):
        errors.append("context must be an object")
    if ws["selection"] is not None and not isinstance(ws["selection"], dict):
        errors.append("selection must be an object or null")
    history, index = ws["history"], ws["historyIndex"]
    if not isinstance(history, list):
        errors.append("history must be an array")
    elif isinstance(index, bool) or not isinstance(index, int) or not (0 <= index < len(history) or (not history and index == -1)):
        errors.append("historyIndex out of range")
    panes = ws["panes"]
    if not isinstance(panes, list):
        return errors + ["panes must be an array"]
    pane_ids, tab_ids, keys = set(), set(), set()
    for pane in panes:
        if not isinstance(pane, dict) or not _text(pane.get("id")):
            errors.append("pane needs id")
            continue
        pid = pane["id"]
        if pid in pane_ids:
            errors.append("duplicate pane id: " + pid)
        pane_ids.add(pid)
        if pane.get("followMode") not in FOLLOW_MODES:
            errors.append(pid + ": followMode must be on/off")
        ratio = pane.get("widthRatio")
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)):
            errors.append(pid + ": widthRatio must be a number")
        if not isinstance(pane.get("scrollState"), dict):
            errors.append(pid + ": scrollState must be an object")
        if not isinstance(pane.get("focused"), bool):
            errors.append(pid + ": focused must be boolean")
        tabs = pane.get("tabs")
        if not isinstance(tabs, list):
            errors.append(pid + ": tabs must be an array")
            continue
        local = set()
        for tab in tabs:
            tid = tab.get("tabId") if isinstance(tab, dict) else None
            if not _text(tid):
                errors.append(pid + ": tab needs tabId")
                continue
            if tid in tab_ids:
                errors.append("duplicate tabId: " + tid)
            tab_ids.add(tid)
            local.add(tid)
            if not isinstance(tab.get("pinned"), bool):
                errors.append(tid + ": pinned must be boolean")
            if tab.get("viewKind") not in VIEW_KINDS and _text(tab.get("viewKind")):
                errors.append(tid + ": viewKind not in docs/07 list")
            if not isinstance(tab.get("viewState"), dict):
                errors.append(tid + ": viewState must be an object")
            if "anchorId" in tab and not _text(tab["anchorId"]):
                errors.append(tid + ": anchorId must be a non-empty string when present")
            try:
                key = tab_key(tab)
            except ValueError as exc:
                errors.append(tid + ": " + str(exc))
                continue
            if key in keys:
                errors.append(tid + ": duplicate TabKey")
            keys.add(key)
        active = pane.get("activeTabId")
        if (tabs and active not in local) or (not tabs and active is not None):
            errors.append(pid + ": activeTabId does not match tabs")
    if ws["activePaneId"] not in pane_ids:
        errors.append("activePaneId not in panes")
    return errors


def tab_currency(tab, context):
    """'current', 'stale' or 'unknown'. Missing context values are never guessed."""
    for field in ("snapshotId", "profileId"):
        if not _text(context.get(field)):
            return "unknown"
    same = tab.get("snapshotId") == context["snapshotId"] and tab.get("profileId") == context["profileId"]
    return "current" if same else "stale"


def can_replace_tab(tab):
    """Pin only forbids replacing the tab; it does not freeze selection position."""
    return not tab.get("pinned", False)


def follow_targets(ws):
    """Tabs eligible for automatic follow: Follow on, current version only."""
    result = []
    for pane in ws["panes"]:
        if pane.get("followMode") != "on":
            continue
        for tab in pane["tabs"]:
            if tab_currency(tab, ws["context"]) == "current":
                result.append(tab["tabId"])
    return result
