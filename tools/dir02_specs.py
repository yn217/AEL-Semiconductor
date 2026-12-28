"""Inspect and migrate specification paths while retaining docs/ compatibility copies."""
import argparse
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote, unquote, urlsplit, urlunsplit

if __package__:
    from .audit_spec_links import FENCE, INLINE, REFERENCE, audit
else:
    from audit_spec_links import FENCE, INLINE, REFERENCE, audit

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "inventory/dir02-spec-moves.json"
CATEGORIES = ("product", "architecture", "data-model", "workbench", "traceability", "specification-authoring",
              "combination-analysis", "verification", "hardware", "analysis-engine", "ai-harness", "integration",
              "performance", "security", "acceptance", "proposals", "superseded")


def project(text, source, destination, moves, root=ROOT):
    """Rebase Markdown links and map migrated documents to their new locations."""
    source, destination = root / source, root / destination
    fence = None
    result = []
    for line in text.splitlines(keepends=True):
        marker = FENCE.match(line.rstrip("\r\n"))
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            result.append(line)
            continue
        if marker:
            fence = marker[1]
            result.append(line)
            continue
        matches = list(INLINE.finditer(line))
        reference = REFERENCE.match(line)
        if reference:
            matches.append(reference)
        for match in sorted(matches, key=lambda m: m.start(1), reverse=True):
            raw = match[1]
            angled = raw.startswith("<") and raw.endswith(">")
            url = raw[1:-1] if angled else raw
            parsed = urlsplit(url)
            if parsed.scheme or parsed.netloc or not parsed.path or parsed.path.startswith("/"):
                continue
            target = (source.parent / unquote(parsed.path)).resolve()
            try:
                relative = target.relative_to(root.resolve()).as_posix()
            except ValueError:
                continue
            mapped = root / moves.get(relative, relative)
            path = Path(os.path.relpath(mapped, destination.parent)).as_posix()
            url = urlunsplit(parsed._replace(path=quote(path, safe="/._-~")))
            replacement = "<" + url + ">" if angled else url
            line = line[:match.start(1)] + replacement + line[match.end(1):]
        result.append(line)
    return "".join(result)


def check(entries, root=ROOT):
    if __package__:
        from .dir_paths import unique_moves
    else:
        from dir_paths import unique_moves
    try:
        validated = unique_moves((e["old_path"], e["new_path"], "DIR-02") for e in entries)
    except (KeyError, TypeError, ValueError) as exc:
        return ["invalid specification mapping: " + str(exc)]
    moves = {old: new for old, (new, _) in validated.items()}
    errors = []
    for entry in entries:
        category = entry.get("category")
        if (category not in CATEGORIES or not entry["old_path"].startswith("docs/")
                or not entry["new_path"].startswith("specifications/" + str(category) + "/")):
            errors.append("invalid specification category: " + entry["old_path"])
    for old, new in moves.items():
        if not (root / old).is_file() or not (root / new).is_file():
            errors.append(f"missing: {old} -> {new}")
            continue
        expected = project((root / old).read_text(encoding="utf8"), old, new, moves, root)
        if expected != (root / new).read_text(encoding="utf8"):
            errors.append(f"compatibility copy differs: {old} -> {new}")
    existing = [path for path in moves.values() if (root / path).is_file()]
    errors.extend(str(item) for item in audit(root, existing)["broken"])
    return errors


def indexes(entries):
    groups = {category: [] for category in CATEGORIES}
    for entry in entries:
        groups.setdefault(entry["category"], []).append(entry["new_path"])
    result = {}
    root = ["# 仕様書索引", "", "分類は承認状態を変更しません。旧 `docs/` パスは互換用に維持します。", ""]
    for category, paths in sorted(groups.items()):
        root.append(f"- [{category}]({category}/INDEX.md)")
        lines = [f"# {category}", ""]
        if not paths:
            lines.extend(["分類済み文書はありません。", ""])
        lines.extend(f"- [{Path(path).name}]({Path(path).name})" for path in sorted(paths))
        result[f"specifications/{category}/INDEX.md"] = "\n".join(lines) + "\n"
    result["specifications/INDEX.md"] = "\n".join(root) + "\n"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--import-legacy", action="store_true", help="initialize classified copies from docs")
    action.add_argument("--sync-legacy", action="store_true", help="update compatibility copies from specifications")
    action.add_argument("--write-index", action="store_true", help="regenerate navigation indexes")
    args = parser.parse_args()
    entries = json.loads(LEDGER.read_text(encoding="utf8"))["entries"]
    moves = {entry["old_path"]: entry["new_path"] for entry in entries}
    if args.import_legacy:
        for old, new in moves.items():
            dest = ROOT / new
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(project((ROOT / old).read_text(encoding="utf8"), old, new, moves), encoding="utf8", newline="\n")
    if args.sync_legacy:
        reverse = {new: old for old, new in moves.items()}
        for old, new in moves.items():
            current = (ROOT / new).read_text(encoding="utf8")
            legacy = (ROOT / old).read_text(encoding="utf8")
            if project(legacy, old, new, moves) != current:
                (ROOT / old).write_text(project(current, new, old, reverse), encoding="utf8", newline="\n")
    expected_indexes = indexes(entries)
    if args.write_index:
        for name, content in expected_indexes.items():
            dest = ROOT / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf8", newline="\n")
    errors = check(entries)
    for name, content in expected_indexes.items():
        if not (ROOT / name).is_file() or (ROOT / name).read_text(encoding="utf8") != content:
            errors.append(f"index differs: {name}")
    print("\n".join(errors) if errors else f"OK: {len(entries)} specification mappings")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
