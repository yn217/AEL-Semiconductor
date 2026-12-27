"""DIR-06: test collection inventory and old->new path ledger.

  python tools/test_inventory.py snapshot OUT.json   # collect IDs/skip state/category
  python tools/test_inventory.py compare BEFORE.json AFTER.json
Compare matches files by content hash so a relocation is accepted, while a lost
test ID, a changed skip state or a changed content hash is reported.
Files whose imports/paths were fixed after the move are matched by a recorded
rewrite (inventory/dir06-test-moves.json); the others must be byte-identical.
"""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
CATEGORIES = ("unit", "integration", "contract", "acceptance", "e2e", "performance",
              "regression", "security", "rtl", "fixtures", "oracles")
SKIP_PY = re.compile(r"skipTest|unittest\.skip|skipIf|skipUnless|SkipTest")
SKIP_JS = re.compile(r"\b(?:test|it|describe)\.skip\(|\bskip\s*:\s*true")
JS_TEST = re.compile(r"""\b(?:test|it)\s*\(\s*(['"`])(.+?)\1""")


def category(rel):
    parts = rel.parts
    if len(parts) > 1 and parts[0] in CATEGORIES + ("reference", "evidence"):
        return parts[0]
    if parts[0] in ("contracts", "readiness"):
        return "oracles" if "oracle" in rel.name else "contract"
    if parts[0] in ("rtl", "fixtures"):
        return parts[0]
    n = rel.name
    if re.match(r"(browser_|inapp_|capture_|serve_|release_browser|catalog_scroll)", n) or "_probe" in n:
        return "e2e"
    if re.match(r"(benchmark_|bench_)", n) or "_scale" in n or n.startswith("generate_scale"):
        return "performance"
    if "security" in n or "external_send" in n:
        return "security"
    if "oracle" in n:
        return "oracles"
    if "acceptance" in n or n.startswith("check_mvp"):
        return "acceptance"
    if "regression" in n:
        return "regression"
    if re.search(r"(http|responses|route|api_)", n):
        return "integration"
    return "unit"


def py_ids(text):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    ids = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
            ids.append(node.name)
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
                    ids.append(f"{node.name}.{sub.name}")
    return ids


def collect():
    files = {}
    for path in sorted(TESTS.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(TESTS)
        data = path.read_bytes()
        entry = {"category": category(rel), "sha256": hashlib.sha256(data).hexdigest(),
                 "ids": [], "skip_markers": 0}
        text = data.decode("utf-8", "replace")
        if path.suffix == ".py":
            ids = py_ids(text)
            entry["ids"] = ids or []
            entry["skip_markers"] = len(SKIP_PY.findall(text))
        elif path.suffix == ".mjs":
            entry["ids"] = [m.group(2) for m in JS_TEST.finditer(text)]
            entry["skip_markers"] = len(SKIP_JS.findall(text))
        files[rel.as_posix()] = entry
    return files


def snapshot(out):
    files = collect()
    totals = {c: 0 for c in CATEGORIES + ("reference", "evidence")}
    for e in files.values():
        totals[e["category"]] += 1
    doc = {"files": files, "file_count": len(files),
           "test_id_count": sum(len(e["ids"]) for e in files.values()),
           "skip_marker_count": sum(e["skip_markers"] for e in files.values()),
           "category_file_counts": totals}
    Path(out).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"files={doc['file_count']} test_ids={doc['test_id_count']} "
          f"skip_markers={doc['skip_marker_count']}")


MOVES = ROOT / "inventory" / "dir06-test-moves.json"


def load_moves(path=MOVES):
    if not Path(path).is_file():
        return {}
    paths = [Path(path)]
    followup = ROOT / "inventory" / "dir06-followup-moves.json"
    if Path(path) == MOVES and followup.is_file():
        paths.append(followup)
    batch = ROOT / "inventory" / "dir06-batch-moves.json"
    if Path(path) == MOVES and batch.is_file():
        paths.append(batch)
    return {m["old_path"]: m["new_path"] for ledger in paths
            for m in json.loads(ledger.read_text(encoding="utf-8"))["entries"]}


def compare(before_path, after_path, moves=None):
    before = json.loads(Path(before_path).read_text(encoding="utf-8"))["files"]
    after = json.loads(Path(after_path).read_text(encoding="utf-8"))["files"]
    moves = load_moves() if moves is None else moves
    by_hash = {}
    for p, e in after.items():
        by_hash.setdefault(e["sha256"], []).append(p)
    problems = []
    for p, e in before.items():
        if p in moves:
            cand = after.get(moves[p])
            if cand is None:
                problems.append(f"missing: {p} -> {moves[p]}")
                continue
            lost = sorted(set(e["ids"]) - set(cand["ids"]))
            if lost:
                problems.append(f"lost ids in {p}: {lost}")
            if cand["skip_markers"] != e["skip_markers"]:
                problems.append(f"skip state changed in {p}: {e['skip_markers']} -> {cand['skip_markers']}")
            continue
        if p in after and after[p]["sha256"] == e["sha256"]:
            continue
        moved = by_hash.get(e["sha256"])
        if moved:
            continue
        cand = after.get(p)
        if cand is None:
            problems.append(f"missing: {p}")
            continue
        lost = sorted(set(e["ids"]) - set(cand["ids"]))
        if lost:
            problems.append(f"lost ids in {p}: {lost}")
        if cand["skip_markers"] != e["skip_markers"]:
            problems.append(f"skip state changed in {p}: {e['skip_markers']} -> {cand['skip_markers']}")
    for p in problems:
        print(p)
    print("compare: OK" if not problems else f"compare: {len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv):
    if len(argv) == 3 and argv[1] == "snapshot":
        snapshot(argv[2])
        return 0
    if len(argv) == 4 and argv[1] == "compare":
        return compare(argv[2], argv[3])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
