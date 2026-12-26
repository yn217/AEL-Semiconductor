"""Build a navigation index without moving or rewriting normative documents."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    "製品・受入・計画": {1, 4, 5, 11, 22, 24, 26, 31, 35, 37, 100},
    "仕様・関連付け": {2, 8, 10, 16, 28, 30, 33, 34, 36, 67, 71, 76, 83, 84},
    "画面・操作": {3, 6, 7, 17, 21, 23, 27, 29, 34, 69, 70, 72, 73, 74, 75, 77, 78, 96},
    "検証・実行": {9, 15, 25, 36, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 68, 82},
    "半導体設計契約": {12, 13, 37, 38, 39, 40, *range(41, 55), *range(89, 93)},
    "AI・探索": {14, 35, 36, *range(79, 82), *range(85, 89)},
    "基盤・運用": {18, 19, 20, 32, 38, *range(93, 96), 97, 98, 99},
}
# Some document numbers are reused. Resolve those by their filename.
OVERRIDES = {
    "34-workbench-runtime.md": "画面・操作",
    "34-operation-combination-workbench.md": "仕様・関連付け",
    "35-acceptance-audit.md": "製品・受入・計画",
    "35-operation-extraction-and-exploration.md": "AI・探索",
    "36-fifo-simulation.md": "検証・実行",
    "36-specification-gap-review-workbench.md": "仕様・関連付け",
    "37-mvp-readiness.md": "製品・受入・計画",
    "37-register-map-workbench.md": "半導体設計契約",
    "38-technology-spike.md": "基盤・運用",
    "38-datapath-numeric-contract.md": "半導体設計契約",
}


def build(directory):
    groups = {name: [] for name in GROUPS}
    unresolved = []
    for path in sorted(directory.glob("*.md")):
        match = re.match(r"^(\d{2,3})-", path.name)
        if not match:
            continue
        number = int(match.group(1))
        choices = [name for name, ids in GROUPS.items() if number in ids]
        group = OVERRIDES.get(path.name) or (choices[0] if len(choices) == 1 else None)
        if group:
            groups[group].append((number, path.name))
        else:
            unresolved.append(path.name)
    lines = ["# 機能別仕様索引", "", "参照用の索引です。正本の位置と規範優先順位は変更しません。", ""]
    for name, entries in groups.items():
        lines.extend(["## " + name, ""])
        lines.extend(f"- [{filename}]({filename})" for _, filename in sorted(entries))
        lines.append("")
    if unresolved:
        lines.extend(["## 分類未確定", ""])
        lines.extend("- " + name for name in unresolved)
        lines.append("")
    return "\n".join(lines), unresolved


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    directory = ROOT / "docs"
    target = directory / "specification-by-function.md"
    text, unresolved = build(directory)
    if args.check:
        return int(bool(unresolved) or not target.exists() or target.read_text(encoding="utf8") != text)
    target.write_text(text, encoding="utf8", newline="\n")
    return int(bool(unresolved))


if __name__ == "__main__":
    raise SystemExit(main())
