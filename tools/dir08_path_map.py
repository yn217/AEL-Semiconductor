"""DIR-08: old path -> current path map across the DIR-03..06 move records.

Usage:
  python tools/dir08_path_map.py check            # every ledger entry resolves to an existing file
  python tools/dir08_path_map.py show OLD_PATH    # print the current path
Move sources: inventory/dir02-spec-moves.json, inventory/dir03-package-moves.json, inventory/dir06-test-moves.json,
viewer_paths.MOVED (DIR-04), contracts/LEDGER.json (DIR-05).
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def move_map():
    """Return {old_path: (new_path, source)} for every recorded move."""
    moves = {}
    for e in _load("inventory/dir02-spec-moves.json")["entries"]:
        moves[e["old_path"]] = (e["new_path"], "DIR-02")
    for m in _load("inventory/dir03-package-moves.json")["moves"]:
        moves[m["old_path"]] = (m["new_path"], "DIR-03")
    from viewer_paths import MOVED

    for old, new in MOVED.items():
        moves["viewer/" + old] = ("viewer/" + new, "DIR-04")
    for e in _load("contracts/LEDGER.json")["entries"]:
        moves[e["legacy_path"]] = (e["path"], "DIR-05")
    for ledger in ("inventory/dir06-test-moves.json", "inventory/dir06-followup-moves.json", "inventory/dir06-batch-moves.json"):
        for e in _load(ledger)["entries"]:
            moves["tests/" + e["old_path"]] = ("tests/" + e["new_path"], "DIR-06")
    return moves


def current_path(old, moves=None):
    moves = move_map() if moves is None else moves
    return moves[old][0] if old in moves else old


def check(ledger_rel="inventory/dir-migration-ledger.json"):
    """Return errors for ledger files that exist at neither the old nor the recorded new path."""
    moves = move_map()
    errors = []
    for e in _load(ledger_rel)["entries"]:
        old = e["old_path"]
        now = current_path(old, moves)
        if not os.path.isfile(os.path.join(ROOT, now)):
            errors.append("missing: %s (expected at %s)" % (old, now))
        elif old in moves and old != now and os.path.isfile(os.path.join(ROOT, old)):
            if moves[old][1] not in {"DIR-02", "DIR-03"}:
                errors.append("old path still present after move: " + old)
    return errors


def drift(ledger_rel="inventory/dir-migration-ledger.json", tracked=None):
    """Compare the fixed inventory with today's tracked paths without rewriting it."""
    moves = move_map()
    baseline = {entry["old_path"] for entry in _load(ledger_rel)["entries"]}
    if tracked is None:
        raw = subprocess.check_output(["git", "-C", ROOT, "ls-files", "-z"])
        tracked = set(raw.decode("utf-8").split("\0")) - {""}
    else:
        tracked = set(tracked)
    expected = {old: moves.get(old, (old, None))[0] for old in baseline}
    missing = sorted(old for old, new in expected.items() if new not in tracked)
    destinations = set(expected.values())
    wrappers = {old for old, (_, phase) in moves.items() if phase in {"DIR-02", "DIR-03"}}
    added = sorted(tracked - destinations - wrappers)
    return {"baselineCount": len(baseline), "trackedCount": len(tracked),
            "missing": missing, "addedSinceBaseline": added}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "show":
        print(current_path(sys.argv[2]))
    elif cmd == "drift":
        report = drift()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(1 if report["missing"] else 0)
    else:
        errs = check()
        print("errors:", len(errs))
        for e in errs[:30]:
            print(" ", e)
        sys.exit(1 if errs else 0)
