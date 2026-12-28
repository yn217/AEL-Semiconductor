"""Historical anchors and current, unreviewed revisions for DIR-06 batch moves.

Recording collects test IDs only. It never runs test methods.
"""
import ast
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = "825657a344ab9dea7999ad8298a9464b80c4acde"
HISTORICAL_LEDGER_SHA256 = "cc24c1d9db9c1163bc76b7b9ce0a692e163d079a23fafab8dec7bd87f0c21b6f"
PENDING_BASELINE = "e6d89afc66f1cc903058c7fe60b3e0bb57cfced4"
LEDGER = "inventory/dir06-batch-moves.json"
REVISIONS = "inventory/dir06-batch-revisions.json"
SCRIPT_ONLY = {"unit/test_high_order_exploration.py", "oracles/test_fifo_decision_oracle_independent.py"}


def git(root, *args, data=None):
    return subprocess.run(["git", *args], cwd=root, input=data, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def digest(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def git_objects(root, expressions):
    """Read Git blobs in a single batch. Missing objects remain explicit."""
    if not expressions:
        return {}
    raw = git(root, "cat-file", "--batch", data=("\n".join(expressions) + "\n").encode("utf8"))
    result, offset = {}, 0
    for expression in expressions:
        end = raw.index(b"\n", offset)
        header = raw[offset:end].split()
        if len(header) == 2 and header[1] == b"missing":
            result[expression] = None
            offset = end + 1
            continue
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError("Unexpected Git object: " + expression)
        size = int(header[2])
        result[expression] = raw[end + 1:end + 1 + size]
        offset = end + size + 2
    return result


def historical_ledger(root):
    raw = git(root, "show", HISTORICAL + ":" + LEDGER)
    if digest(raw) != HISTORICAL_LEDGER_SHA256:
        raise ValueError("Historical ledger digest mismatch")
    return json.loads(raw)["entries"]


def anchors(root, historical):
    """Find the commit that first recorded each historical move."""
    commits = git(root, "log", "--reverse", "--format=%H", HISTORICAL, "--", LEDGER).decode().splitlines()
    wanted = {e["old_path"] for e in historical}
    result = {}
    for commit in commits:
        entries = json.loads(git(root, "show", commit + ":" + LEDGER))["entries"]
        for entry in entries:
            old = entry["old_path"]
            if old in wanted and old not in result:
                result[old] = commit
    if set(result) != wanted:
        raise ValueError("Historical move anchors incomplete")
    return result


def collection_delta(before, after):
    old = {item["id"]: item for item in before}
    new = {item["id"]: item for item in after}
    return {
        "added": sorted(new.keys() - old.keys()),
        "removed": sorted(old.keys() - new.keys()),
        "changed": sorted(key for key in old.keys() & new.keys() if old[key] != new[key]),
    }


def entries_digest(entries):
    return digest(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf8"))


def collect_scoped(path, entry):
    """Do not execute script-style tests while checking their empty unittest collection."""
    if entry["new_path"] in SCRIPT_ONLY:
        syntax = ast.parse(path.read_text(encoding="utf8"))
        if entry["collection"] or any(isinstance(n, ast.ClassDef) or
                isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "load_tests"
                for n in ast.walk(syntax)):
            raise ValueError("Script-only collection changed: " + entry["new_path"])
        return []
    from tools.dir06_followup_check import collect
    return collect(path)


def verify_sources(root, entries, anchor_map, pending_baseline):
    """Verify the original source and moved content against immutable Git objects."""
    expressions = []
    for e in entries:
        anchor = anchor_map.get(e["old_path"])
        if anchor:
            expressions.extend([anchor + "^:tests/" + e["old_path"], HISTORICAL + ":tests/" + e["new_path"]])
        else:
            expressions.append(pending_baseline + ":tests/" + e["old_path"])
    objects = git_objects(root, expressions)
    errors = []
    for e in entries:
        anchor = anchor_map.get(e["old_path"])
        before = anchor + "^:tests/" + e["old_path"] if anchor else pending_baseline + ":tests/" + e["old_path"]
        if objects.get(before) is None or digest(objects[before]) != e["sha256_before"]:
            errors.append("original source: " + e["old_path"])
        if anchor:
            after = HISTORICAL + ":tests/" + e["new_path"]
            if objects.get(after) is None or digest(objects[after]) != e["sha256_after"]:
                errors.append("historical move: " + e["new_path"])
    return errors


def record(root=ROOT):
    """Explicitly record the current collection for changed files as unreviewed."""
    from tools.test_inventory import SKIP_PY
    historical = historical_ledger(root)
    ledger = json.loads((root / LEDGER).read_text(encoding="utf8"))["entries"]
    if ledger[:len(historical)] != historical:
        raise ValueError("Historical entries were changed")
    anchor_map = anchors(root, historical)
    pending_baseline = PENDING_BASELINE
    errors = verify_sources(root, ledger, anchor_map, pending_baseline)
    if errors:
        raise ValueError("\n".join(errors[:30]))
    revisions = []
    reused_paths = []
    for entry in ledger:
        path = root / "tests" / entry["new_path"]
        old = root / "tests" / entry["old_path"]
        if old.is_file():
            current_old = digest(old.read_bytes())
            expression = pending_baseline + ":tests/" + entry["old_path"]
            original = git_objects(root, [expression])[expression]
            if original is None or digest(original) != current_old or current_old == entry["sha256_before"]:
                raise ValueError("Unverified reused path: " + entry["old_path"])
            reused_paths.append({"old_path": entry["old_path"], "sha256": current_old,
                                 "reason": "Historical path reused by a distinct committed test"})
        if not path.is_file():
            raise ValueError("Invalid move path: " + entry["old_path"])
        raw = path.read_bytes()
        current = digest(raw)
        collection = collect_scoped(path, entry)
        skips = len(SKIP_PY.findall(raw.decode("utf8")))
        if current == entry["sha256_after"] and collection == entry["collection"] and skips == entry["skip_markers"]:
            continue
        revisions.append({
            "new_path": entry["new_path"], "sha256": current,
            "skip_markers": skips,
            "collection": collection, "collection_delta": collection_delta(entry["collection"], collection),
            "review_state": "unreviewed",
        })
    return {"schema": "dir06-batch-revisions/v1", "historical_commit": HISTORICAL,
            "historical_ledger_sha256": HISTORICAL_LEDGER_SHA256,
            "pending_move_baseline": pending_baseline, "move_anchors": anchor_map,
            "pending_entries_sha256": entries_digest(ledger[len(historical):]),
            "reused_paths": reused_paths, "revisions": revisions, "test_methods_executed": False,
            "collection_policy": "Unittest collection imports modules; script-only files are checked statically."}
