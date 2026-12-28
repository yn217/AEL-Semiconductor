"""GUI-023 visibility / cognitive-load rules as testable pure functions.

All dimensions, colors and thresholds are candidates from the issue, not decided values.
"""
from __future__ import annotations

import unicodedata
from collections import Counter

INFO_LEVELS = ("L0", "L1", "L2", "L3", "L4")
AXES = ("spec_definition", "rtl_mapping", "semantic_match", "verification_plan",
        "checker", "execution", "result", "evidence_freshness", "human_approval")
DIFF_KINDS = ("added", "removed", "changed", "moved", "semantic", "unmapped")
DENSITY_ROW_PX = {"compact": 28, "default": 32, "comfortable": 40}
BASE_TYPE = {"body_px": 14, "aux_px": 12, "code_px": 14, "line_height": 1.5}
VIEWPORTS = ((1280, 720), (1440, 900), (1920, 1080), (2560, 1440))
ZOOMS = (1.25, 1.5, 2.0)

# state -> (label, symbol, color); the label and symbol carry meaning without color.
STATUS_STYLE = {
    "selected": ("選択", "▶", "#1f5fbf"),
    "pass": ("確認済みPASS", "✓", "#1a7f37"),
    "caution": ("不確実/注意", "!", "#9a5b00"),
    "fail": ("不一致/FAIL", "✗", "#b3261e"),
    "not_run": ("未実行/対象外", "–", "#595959"),
    "ai_candidate": ("AI候補", "◇", "#6f42c1"),
}
TEXT_CONTRAST = 4.5
LARGE_TEXT_CONTRAST = 3.0
NON_TEXT_CONTRAST = 3.0


def collapsible(level: str, has_warning: bool = False, needed_for_decision: bool = False) -> bool:
    if level not in INFO_LEVELS:
        raise ValueError(f"unknown level {level}")
    if level == "L0" or has_warning or needed_for_decision:
        return False
    return True


def compose_axes(values: dict) -> dict:
    """Return the nine axes unchanged; never merge into one state."""
    unknown = set(values) - set(AXES)
    missing = [a for a in AXES if a not in values]
    if unknown or missing:
        raise ValueError(f"axes mismatch unknown={sorted(unknown)} missing={missing}")
    for a, v in values.items():
        if v not in STATUS_STYLE:
            raise ValueError(f"axis {a}: unknown state {v}")
    return {a: render_status(values[a]) for a in AXES}


def render_status(state: str) -> dict:
    label, symbol, color = STATUS_STYLE[state]
    return {"state": state, "label": label, "symbol": symbol, "color": color}


def _lin(c: int) -> float:
    s = c / 255
    return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4


def _rgb(hexcolor: str) -> tuple:
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def contrast_ratio(fg: str, bg: str) -> float:
    def lum(c):
        r, g, b = (_lin(x) for x in _rgb(c))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def meets_contrast(fg: str, bg: str, kind: str = "text") -> bool:
    need = {"text": TEXT_CONTRAST, "large": LARGE_TEXT_CONTRAST, "non_text": NON_TEXT_CONTRAST}[kind]
    return contrast_ratio(fg, bg) >= need


def row_metrics(density: str, font_scale: float = 1.0) -> dict:
    """Row height never shrinks below the scaled line height, so text is not clipped."""
    base = DENSITY_ROW_PX[density]
    line = BASE_TYPE["body_px"] * font_scale * BASE_TYPE["line_height"]
    return {"font_px": BASE_TYPE["body_px"] * font_scale, "line_px": line,
            "row_px": max(base, round(line + 8))}


def shorten_ids(ids: list, max_len: int = 24) -> list:
    """Shorten long identifiers; collisions of display text get a distinguishing suffix."""
    shown = []
    for s in ids:
        if len(s) <= max_len:
            shown.append(s)
        else:
            keep = max_len - 1
            head = keep // 2
            shown.append(s[:head] + "…" + s[len(s) - (keep - head):])
    out = []
    counts = Counter(shown)
    # A short hash can itself collide. Allocate unique labels for distinct IDs,
    # including IDs whose original (unshortened) text resembles a suffix.
    reserved = set(shown)
    labels = {}
    used = set()
    for s, d in zip(ids, shown):
        if s in labels:
            continue
        candidate = d
        if d != s and counts[d] > 1:
            candidate = f"{d} #{abs(hash_id(s)) % 10000:04d}"
        base, number = candidate, 2
        while candidate in used or (candidate != d and candidate in reserved):
            candidate = f"{base} ({number})"
            number += 1
        labels[s] = candidate
        used.add(candidate)
    for s, d in zip(ids, shown):
        d = labels[s]
        out.append({"id": s, "display": d, "full": s, "truncated": d != s})
    return out


def hash_id(s: str) -> int:
    h = 2166136261
    for ch in s.encode("utf-8"):
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    return h


CONFUSABLE = {"0": "ZERO", "O": "LETTER O", "1": "ONE", "l": "LETTER L", "I": "LETTER I",
              "X": "X", "Z": "Z", "x": "x", "z": "z"}


def confusable_marks(text: str) -> list:
    """Per-character names so 0/O, 1/l/I can be told apart in a screen reader or tooltip."""
    return [(i, ch, CONFUSABLE[ch]) for i, ch in enumerate(text) if ch in CONFUSABLE]


def format_number(value: int, width: int, signed: bool = False, radix: int = 10,
                  unit: str = "") -> dict:
    """Value text with explicit width/sign/radix/unit; out-of-range is an error, not clipped."""
    if width <= 0 or radix not in (2, 10, 16):
        raise ValueError("bad width or radix")
    lo, hi = (-(1 << (width - 1)), (1 << (width - 1)) - 1) if signed else (0, (1 << width) - 1)
    if not lo <= value <= hi:
        raise ValueError(f"{value} does not fit {'s' if signed else 'u'}{width}")
    raw = value & ((1 << width) - 1) if radix != 10 else value
    body = {2: format(raw, f"0{width}b"), 16: format(raw, f"0{(width + 3) // 4}x"),
            10: str(value)}[radix]
    prefix = {2: "b", 10: "d", 16: "h"}[radix]
    return {"text": f"{width}'{'s' if signed else ''}{prefix}{body}", "unit": unit,
            "display": f"{width}'{'s' if signed else ''}{prefix}{body}" + (f" {unit}" if unit else "")}


def classify_diff(old, new, moved: bool = False, semantic: bool = False) -> str:
    if old is None and new is None:
        return "unmapped"
    if old is None:
        return "added"
    if new is None:
        return "removed"
    if semantic:
        return "semantic"
    if moved:
        return "moved"
    return "changed" if old != new else "unchanged"


def collapse_unchanged(kinds: list) -> list:
    """Fold runs of unchanged rows but keep their count for an expand control."""
    out, run = [], 0
    for k in kinds + [None]:
        if k == "unchanged":
            run += 1
            continue
        if run:
            out.append({"folded": run})
            run = 0
        if k is not None:
            out.append({"kind": k})
    return out


def visible_relations(relations: list, selected: str, limit: int = 8) -> dict:
    """Show only relations touching the selection; report hidden count instead of drawing all."""
    mine = [r for r in relations if selected in (r["from"], r["to"])]
    return {"shown": mine[:limit], "hidden": max(0, len(mine) - limit)}


def keep_selection_scroll(selected_y: int, view_top: int, view_h: int, pinned: bool,
                          async_insert_h: int = 0) -> int:
    """New scroll top after async content is inserted above; selection must stay in place."""
    if async_insert_h and selected_y >= view_top:
        return view_top + async_insert_h
    return view_top


def has_unique_visual_encoding() -> bool:
    syms = [v[1] for v in STATUS_STYLE.values()]
    labs = [v[0] for v in STATUS_STYLE.values()]
    cols = [v[2] for v in STATUS_STYLE.values()]
    return len(set(syms)) == len(syms) and len(set(labs)) == len(labs) and len(set(cols)) == len(cols)


def east_asian_mixed(text: str) -> bool:
    kinds = {unicodedata.east_asian_width(c) in ("W", "F") for c in text}
    return kinds == {True, False}
