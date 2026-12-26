"""Produce scoped static evidence for SEC audit issues. Never treats imports as passing tests."""
import ast
import subprocess
from pathlib import Path

from audit_sec_implementation import ROOT, MODULES, GAPS

PHASES = ((634, 1, 4), (635, 5, 8), (636, 9, 13), (637, 14, 18), (638, 19, 20),
          (639, 21, 24), (640, 25, 28), (641, 29, 31), (642, 32, 36))


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8-sig"))


def test_index(root):
    index = {}
    for path in sorted((root / "tests").glob("test_*.py")):
        names = set()
        for node in ast.walk(tree(path)):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        for name in names:
            index.setdefault(name, []).append(path.relative_to(root).as_posix())
    return index


def render(root, revision):
    tests = test_index(root)
    lines = ["# SEC 実装照合の入口と残確認", "", f"調査基準 `{revision}`。静的照合です。",
             "試験ファイルの参照は実行成功の証明ではありません。各要求の受入証跡は対応 Issue を参照してください。", ""]
    for issue, first, last in PHASES:
        lines += [f"## #{issue} · SEC-{first:03}〜{last:03}", ""]
        for number in range(first, last + 1):
            lines += [f"### SEC-{number:03}", ""]
            for module in MODULES[number - 1].split():
                path = root / (module + ".py")
                if not path.is_file():
                    lines.append(f"- `{module}.py` 未検出")
                    continue
                symbols = [f"{n.name}:L{n.lineno}" for n in tree(path).body
                           if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.name.startswith("_")]
                refs = tests.get(module, [])
                lines.append(f"- `{module}.py` · {', '.join(symbols) or '公開定義なし'}")
                lines.append("  - 直接参照試験 · " + (", ".join(f"`{p}`" for p in refs) or "未検出"))
            lines += ["", "残確認 · " + GAPS.get(number, "元 Issue の受入条件と実行証跡を要求単位で照合する。"), ""]
    return "\n".join(lines)


if __name__ == "__main__":
    revision = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    (ROOT / "docs" / "sec-audit-phases.md").write_text(render(ROOT, revision), encoding="utf-8")
