"""DIR-01: build / verify the machine-readable file migration ledger.

Usage:
  python tools/dir_inventory.py build [BASE_SHA]   # writes inventory/dir-migration-ledger.json
  python tools/dir_inventory.py check              # verifies ledger against the pinned base tree
"""
import ast
import collections
import hashlib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "inventory", "dir-migration-ledger.json")
OWNER_UNASSIGNED = "unassigned"
OWNER_POLICY = (
    "全件 owner=unassigned。リポジトリに担当者・チーム・CODEOWNERS の定義が無く、"
    "所有者の割当規則は仕様に無いため推測で割り当てない。割当は別途の判断事項。"
)
DEFAULT_BASE = "4411e8ff05adb6b43feca1b409d19fe9064c3524"
BASELINE = os.path.join(ROOT, "inventory", "baseline-test-results.json")
BASELINE_STATUSES = ("pass", "fail", "not-run")


def check_baseline(ledger, path=BASELINE):
    """Validate the pre-move test result record against the ledger's base SHA."""
    errors = []
    if not os.path.exists(path):
        return ["baseline test result file missing"]
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if rec.get("base_sha") != ledger["base_sha"]:
        errors.append("baseline base_sha differs from ledger base_sha")
    status = rec.get("status")
    if status not in BASELINE_STATUSES:
        errors.append("baseline status invalid: %r" % (status,))
    elif status == "not-run":
        if not rec.get("not_run_reason"):
            errors.append("baseline not-run without reason")
    else:
        for k in ("command", "total", "passed", "failed"):
            if rec.get(k) in (None, ""):
                errors.append("baseline %s missing" % k)
        if status == "pass" and rec.get("failed") not in (0, None):
            errors.append("baseline pass with failures")
    return errors


def viewer_new_path(path):
    """Map a flat viewer/<name> path to its DIR-04 location via viewer_paths.MOVED."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from viewer_paths import MOVED

    name = path[len("viewer/"):]
    return "viewer/" + MOVED[name] if name in MOVED else path


def apply_viewer_layout(entries):
    """Point viewer-source new_path and viewer depends_on at the DIR-04 layout."""
    for e in entries:
        if e["category"] == "viewer-source":
            e["new_path"] = viewer_new_path(e["old_path"])
        e["depends_on"] = [
            viewer_new_path(d) if d.startswith("viewer/") else d for d in e["depends_on"]
        ]
    return entries


def check_viewer_layout(ledger):
    """Return errors where the ledger disagrees with viewer_paths.MOVED or viewer/assets."""
    errors = []
    for e in ledger["entries"]:
        if e["category"] == "viewer-source":
            want = viewer_new_path(e["old_path"])
            if want == e["old_path"] and e["old_path"][len("viewer/"):] not in _moved():
                errors.append("viewer file not in MOVED: " + e["old_path"])
            elif e["new_path"] != want:
                errors.append("viewer new_path differs from MOVED: " + e["old_path"])
        for d in e["depends_on"]:
            if d.startswith("viewer/") and d[len("viewer/"):] in _moved():
                errors.append("viewer depends_on uses old path: " + d)
    return errors


def contract_moves():
    """Old schemas|api|db path -> contracts/ path, from contracts/LEDGER.json (DIR-05)."""
    with open(os.path.join(ROOT, "contracts", "LEDGER.json"), encoding="utf-8") as f:
        return {e["legacy_path"]: e["path"] for e in json.load(f)["entries"]}


def apply_contract_layout(entries):
    moves = contract_moves()
    for e in entries:
        if e["category"] == "contract" and e["old_path"] in moves:
            e["new_path"] = moves[e["old_path"]]
    return entries


def check_contract_layout(ledger):
    """Return errors where a contract entry's new_path disagrees with contracts/LEDGER.json."""
    moves = contract_moves()
    errors = []
    for e in ledger["entries"]:
        if e["category"] != "contract":
            continue
        if e["old_path"] not in moves:
            errors.append("contract not in contracts/LEDGER.json: " + e["old_path"])
        elif e["new_path"] != moves[e["old_path"]]:
            errors.append("contract new_path differs from contracts/LEDGER.json: " + e["old_path"])
    return errors


def _moved():
    viewer_new_path("viewer/x")
    from viewer_paths import MOVED

    return MOVED


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def tree(sha):
    out = git("ls-tree", "-r", "-z", "--full-tree", sha).decode("utf-8")
    entries = {}
    for rec in out.split("\0"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        entries[path] = meta.split()[2]  # blob sha
    return entries


def blob(sha, path):
    return git("show", f"{sha}:{path}")


def classify(path):
    """Return (category, new_path, phase, hold_reason or None)."""
    parts = path.split("/")
    name = parts[-1]
    ext = os.path.splitext(name)[1]
    top = parts[0]
    if len(parts) == 1:
        if ext == ".py":
            return "python-module", "src/ael/" + name, 4, None
        return "root-config", path, 0, None
    if top == ".github":
        return "ci", path, 0, None
    if top == "docs":
        if parts[1] in ("benchmarks", "images", "mockups"):
            return "docs-asset", path, 1, None
        return "spec-doc", path, 1, None  # 仕様の正本: 位置不変
    if top in ("schemas", "api", "db"):
        return "contract", path, 1, None
    if top == "examples":
        return "example-fixture", path, 2, None
    if top == "ip_packs":
        return "ip-pack", path, 2, None
    if top == "evidence":
        return "evidence", path, 2, None
    if top == "viewer":
        return "viewer-source", path, 3, None
    if top == "tools":
        return "tool", path, 3, None
    if top == "tests":
        if len(parts) > 2:
            return "test-data", path, 2, None
        if ext == ".py":
            return "test-python", "tests/python/" + name, 5, None
        if ext in (".mjs", ".cjs"):
            return "test-js", "tests/js/" + name, 5, None
        if ext == ".html":
            return "test-js", "tests/js/" + name, 5, None
        return (
            "unclassified-hold",
            path,
            9,
            "拡張子なしのテスト断片で用途・実行方法が不明。移設先を決められないため保留",
        )
    return "unclassified-hold", path, 9, "分類規則に該当しないため保留"


def status_of(path):
    base = os.path.basename(path).lower()
    if "candidate" in base or "/candidate" in path.lower():
        return "candidate"
    return "official"


PY_IMPORT = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", re.M)
JS_IMPORT = re.compile(r"""(?:from|import)\s*\(?\s*['"](\.{1,2}/[^'"]+)['"]""")


def dependencies(path, data, files):
    deps = set()
    if path.endswith(".py"):
        try:
            mods = set()
            for node in ast.walk(ast.parse(data.decode("utf-8", "replace"))):
                if isinstance(node, ast.Import):
                    mods.update(a.name.split(".")[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    mods.add(node.module.split(".")[0])
        except SyntaxError:
            mods = set(PY_IMPORT.findall(data.decode("utf-8", "replace")))
        for m in mods:
            if m + ".py" in files and m + ".py" != path:
                deps.add(m + ".py")
    elif path.endswith((".mjs", ".js", ".cjs")):
        base = os.path.dirname(path)
        for rel in JS_IMPORT.findall(data.decode("utf-8", "replace")):
            cand = os.path.normpath(os.path.join(base, rel)).replace("\\", "/")
            if cand in files:
                deps.add(cand)
    return sorted(deps)


def build(base):
    files = tree(base)
    rows = []
    for path in sorted(files):
        data = blob(base, path)
        cat, new, phase, hold = classify(path)
        rows.append(
            {
                "old_path": path,
                "new_path": new,
                "category": cat,
                "status": status_of(path),
                "owner": OWNER_UNASSIGNED,
                "depends_on": dependencies(path, data, files),
                "move_phase": phase,
                "hold_reason": hold,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
        )
    by_hash = collections.defaultdict(list)
    for r in rows:
        if r["bytes"] > 0:
            by_hash[r["sha256"]].append(r["old_path"])
    duplicates = sorted(v for v in by_hash.values() if len(v) > 1)
    for r in rows:
        r["duplicate_of"] = next(
            (v[0] for v in duplicates if r["old_path"] in v and r["old_path"] != v[0]), None
        )
    docs_nums = collections.defaultdict(list)
    for r in rows:
        m = re.match(r"docs/(\d+)-", r["old_path"])
        if m:
            docs_nums[m.group(1)].append(r["old_path"])
    return {
        "schema": "dir-migration-ledger/v1",
        "base_sha": base,
        "target_layout_status": "candidate",
        "note": (
            "new_path は候補。目的配置の正式決定文書が無いため、spec-doc/contract/example/evidence/"
            "tool は位置不変、ルート直下のPythonモジュールとtests直下のみ移設候補とした。"
            "viewer は viewer_paths.MOVED の DIR-04 配置（app/components/features/rendering/state/"
            "workers/services/styles）を new_path とし、depends_on も新パス。viewer/assets は置くべき"
            "ファイルが無い（画像・フォント等の静的資産が viewer/ に存在しない）ため作らない。"
            "contract は contracts/{schemas,api,db}/ へ内容不変で移設済み（contracts/LEDGER.json が"
            "旧新パス・official/candidate・sha256 の正本）。"
            "owner は未割当。移設は本台帳のPRとは別PRで行う。"
        ),
        "owner_policy": OWNER_POLICY,
        "summary": {
            "files": len(rows),
            "hold": sum(1 for r in rows if r["category"] == "unclassified-hold"),
            "by_category": dict(sorted(collections.Counter(r["category"] for r in rows).items())),
        },
        "duplicate_groups": duplicates,
        "docs_number_collisions": {k: v for k, v in sorted(docs_nums.items()) if len(v) > 1},
        "entries": apply_contract_layout(apply_viewer_layout(rows)),
    }


def check(ledger_path=LEDGER):
    with open(ledger_path, encoding="utf-8") as f:
        ledger = json.load(f)
    errors = []
    files = tree(ledger["base_sha"])
    entries = ledger["entries"]
    olds = [e["old_path"] for e in entries]
    news = [e["new_path"] for e in entries]
    if len(set(olds)) != len(olds):
        errors.append("old_path duplicated")
    if set(olds) != set(files):
        errors.append(
            "tracked files mismatch: missing=%s extra=%s"
            % (sorted(set(files) - set(olds))[:5], sorted(set(olds) - set(files))[:5])
        )
    for p, n in collections.Counter(news).items():
        if n > 1:
            errors.append("new_path collision: " + p)
    for e in entries:
        if not e.get("category"):
            errors.append("unclassified: " + e["old_path"])
        if e["category"] == "unclassified-hold" and not e.get("hold_reason"):
            errors.append("hold without reason: " + e["old_path"])
        if e["category"] != "unclassified-hold" and e.get("hold_reason"):
            errors.append("reason on non-hold: " + e["old_path"])
        if e["status"] not in ("official", "candidate"):
            errors.append("bad status: " + e["old_path"])
        if e.get("owner") == OWNER_UNASSIGNED and not ledger.get("owner_policy"):
            errors.append("unassigned owner without stated reason: " + e["old_path"])
    errors += check_viewer_layout(ledger)
    errors += check_contract_layout(ledger)
    return errors


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "build":
        base = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_BASE
        led = build(base)
        os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
        with open(LEDGER, "w", encoding="utf-8", newline="\n") as f:
            json.dump(led, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(json.dumps(led["summary"], ensure_ascii=False))
    else:
        errs = check()
        print("errors:", len(errs))
        for e in errs[:20]:
            print(" ", e)
        sys.exit(1 if errs else 0)
