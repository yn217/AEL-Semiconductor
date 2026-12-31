"""Workbench command inventory: every button in viewer/app/index.html (plus the buttons app code adds at
runtime) must be listed in tests/contracts/workbench-command-inventory.json with its destination
(menu / group / surface), target and enable condition. Nothing may be shown that is not listed."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "tests/contracts/workbench-command-inventory.json"
MARKDOWN_PATH = ROOT / "tests/contracts/workbench-command-inventory.md"
VOID = {"meta", "link", "input", "br", "img", "hr"}
SURFACE_BY_ID = {
    "work-commands": "work-commands", "work-guide": "work-guide", "work-mode": "work-tabs",
    "pane-switch": "pane-switch", "relation-bar": "relation-bar", "related-stepper": "related-stepper",
    "trace-dock": "dock", "connection-warning": "connection-warning",
    "engineering-categories": "engineering-categories",
}
SURFACE_BY_CLASS = {"global-commands": "global-menu", "pane-commands": "pane-commands"}
RUNTIME_INSERT = re.compile(
    r"(?:\$\('(?:[\w-]+-commands|ai-open|right-kind)'\)|document\.querySelector\('header'\)|\w+Button)"
    r"\.(?:append|before|after|prepend)\((\w+)\)")
RUNTIME_BUTTON = re.compile(r"\b(\w+)\s*=\s*document\.createElement\('button'\)")
FILE_MARK = "\n/*@@file-boundary@@*/\n"


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.rows, self._capture = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "button":
            self._capture = {"attrs": a, "ancestors": list(self.stack), "text": ""}
        if tag == "summary" and self.stack:
            self._capture = self._capture or {"summary_of": self.stack[-1], "text": ""}
        if tag not in VOID:
            self.stack.append({"tag": tag, "attrs": a, "summary": ""})

    def handle_data(self, data):
        if self._capture is not None:
            self._capture["text"] += data

    def handle_endtag(self, tag):
        if tag in ("button", "summary") and self._capture is not None:
            cap, self._capture = self._capture, None
            if "summary_of" in cap:
                cap["summary_of"]["summary"] = " ".join(cap["text"].split())
            else:
                self.rows.append(cap)
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break


def command_key(attrs, text):
    if attrs.get("id"):
        return attrs["id"]
    for name, value in attrs.items():
        if name.startswith("data-"):
            return f"{name}={value}" if value else name
    return "text:" + " ".join(text.split())


def parse_static(html):
    parser = _Parser()
    parser.feed(html)
    rows = []
    for cap in parser.rows:
        a, destination, surface = cap["attrs"], None, None
        for el in reversed(cap["ancestors"]):
            ea = el["attrs"]
            if destination is None:
                if el["tag"] == "details" and "data-command-menu" in ea:
                    destination = "menu:" + el["summary"]
                elif "command-group" in (ea.get("class") or "").split() and ea.get("aria-label"):
                    destination = "group:" + ea["aria-label"]
            surface = surface or SURFACE_BY_ID.get(ea.get("id")) or next(
                (v for k, v in SURFACE_BY_CLASS.items() if k in (ea.get("class") or "").split()), None)
        tags = {el["tag"] for el in cap["ancestors"]}
        if surface is None:
            surface = "pane-header" if "h2" in tags else "header" if "header" in tags else None
        if surface is None:
            surface = "UNCLASSIFIED"
        rows.append({
            "key": command_key(a, cap["text"]), "label": " ".join(cap["text"].split()),
            "surface": surface, "destination": destination or surface,
            "initial": "hidden" if "hidden" in a else "disabled" if "disabled" in a else "enabled",
        })
    return rows


def _wiring_needles(key, override):
    if override:
        return [override]
    if key.startswith("text:"):
        return []
    name = key.split("=")[0]
    return [name] if name.startswith("data-") else [f"'{key}'", f'"{key}"', f"#{key}"]


def runtime_labels(js_text):
    labels = {}
    for chunk in js_text.split(FILE_MARK):
        buttons = set(RUNTIME_BUTTON.findall(chunk))
        for var in sorted(set(RUNTIME_INSERT.findall(chunk)) & buttons):
            for label in re.findall(rf"\b{re.escape(var)}\.textContent\s*=\s*'([^']+)'", chunk):
                labels.setdefault(label, var)
    return labels


def check_inventory(html, contract, js_text):
    errors = []
    rows = parse_static(html)
    keys = [r["key"] for r in rows]
    errors += [f"duplicate static key {k}" for k in sorted({k for k in keys if keys.count(k) > 1})]
    static = contract["static"]
    for r in rows:
        k = r["key"]
        if r["surface"] == "UNCLASSIFIED":
            errors.append(f"{k}: button outside any known command surface")
        entry = static.get(k)
        if entry is None:
            errors.append(f"{k}: button not in inventory (unlisted operation)")
            continue
        for field in ("surface", "destination", "initial"):
            if entry.get(field) != r[field]:
                errors.append(f"{k}: {field} is {r[field]!r} in HTML but {entry.get(field)!r} in inventory")
        if not any(n in js_text for n in _wiring_needles(k, entry.get("wiring"))) and \
                not k.startswith("text:"):
            errors.append(f"{k}: no handler found in viewer scripts (not provided)")
    errors += [f"{k}: inventory entry has no button in HTML" for k in static if k not in keys]
    dynamic = contract["dynamic"]
    dkeys = [d["key"] for d in dynamic]
    errors += [f"duplicate dynamic key {k}" for k in sorted({k for k in dkeys if dkeys.count(k) > 1})]
    errors += [f"{k}: dynamic key also static" for k in dkeys if k in static]
    for d in dynamic:
        src = ROOT / "viewer" / d.get("source", "")
        if not d.get("source") or not src.is_file() or d.get("needle", "\0") not in src.read_text(encoding="utf-8"):
            errors.append(f"{d['key']}: dynamic source/needle not found in viewer code")
    for d in dynamic:
        var = re.match(r"(\w+)\.textContent=", d.get("needle", ""))
        if d["key"].startswith("text:") and var and not re.search(
                rf"bindLazyButton\(\s*{var.group(1)}\s*,|\b{var.group(1)}\.onclick|\bbutton:{var.group(1)}\b", js_text):
            errors.append(f"{d['key']}: runtime button has no handler in viewer scripts (not provided)")
    dlabels = [d["label"] for d in dynamic]
    errors += [f"duplicate dynamic label {k}" for k in sorted({k for k in dlabels if dlabels.count(k) > 1})]
    listed = set(dlabels) | {r["label"] for r in rows} | {e["label"] for e in contract.get("runtimeExcluded", [])}
    for label, var in runtime_labels(js_text).items():
        if label not in listed:
            errors.append(f"{label}: runtime-added button ({var}) not in inventory (unlisted operation)")
    for entry_key, entry in [*static.items(), *((d["key"], d) for d in dynamic)]:
        for field in ("target", "condition"):
            if not str(entry.get(field, "")).strip():
                errors.append(f"{entry_key}: {field} missing")
    return errors


def merged_rows(html, contract):
    by_key = {r["key"]: r for r in parse_static(html)}
    out = []
    for k, e in contract["static"].items():
        r = by_key.get(k, {})
        out.append({"key": k, "label": r.get("label", ""), "kind": "static", **{
            f: e[f] for f in ("surface", "destination", "target", "condition", "initial")}})
    for d in contract["dynamic"]:
        out.append({"key": d["key"], "label": d["label"], "kind": "dynamic", **{
            f: d[f] for f in ("surface", "destination", "target", "condition")}, "initial": "runtime"})
    return out


def render_markdown(rows):
    head = ("# Workbench コマンド一覧 (移設先・対象・活性条件)\n\n"
            "tests/contracts/workbench-command-inventory.json と viewer/app/index.html から "
            "`python tests/workbench_command_inventory.py` で生成。手で編集しない。\n\n"
            "| キー | ラベル | 種別 | 面 | 移設先 | 対象 | 活性条件 | 初期状態 |\n|---|---|---|---|---|---|---|---|\n")
    esc = lambda s: str(s).replace("|", "\\|")
    return head + "".join(
        "| " + " | ".join(esc(r[c]) for c in
                          ("key", "label", "kind", "surface", "destination", "target", "condition", "initial")) + " |\n"
        for r in rows)


def load():
    html = (ROOT / "viewer/app/index.html").read_text(encoding="utf-8")
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    js = FILE_MARK.join(p.read_text(encoding="utf-8") for ext in ("*.js", "*.mjs")
                        for p in (ROOT / "viewer").rglob(ext))
    return html, contract, js


if __name__ == "__main__":
    h, c, _ = load()
    MARKDOWN_PATH.write_text(render_markdown(merged_rows(h, c)), encoding="utf-8", newline="\n")
    print(f"wrote {MARKDOWN_PATH}")
