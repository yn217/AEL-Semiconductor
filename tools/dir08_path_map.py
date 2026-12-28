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
    """Return validated {old_path: (new_path, source)} for every recorded move."""
    if __package__:
        from .dir_paths import unique_moves
    else:
        from dir_paths import unique_moves
    records = []
    for ledger, key, prefix, phase in (
        ("inventory/dir02-spec-moves.json", "entries", "", "DIR-02"),
        ("inventory/dir03-package-moves.json", "moves", "", "DIR-03"),
        ("inventory/dir06-test-moves.json", "entries", "tests/", "DIR-06"),
        ("inventory/dir06-followup-moves.json", "entries", "tests/", "DIR-06"),
        ("inventory/dir06-batch-moves.json", "entries", "tests/", "DIR-06"),
    ):
        for entry in _load(ledger)[key]:
            records.append((prefix + entry["old_path"], prefix + entry["new_path"], phase))
    from viewer_paths import MOVED
    records.extend(("viewer/" + old, "viewer/" + new, "DIR-04") for old, new in MOVED.items())
    for entry in _load("contracts/LEDGER.json")["entries"]:
        records.append((entry["legacy_path"], entry["path"], "DIR-05"))
    return unique_moves(records)


def current_path(old, moves=None):
    moves = move_map() if moves is None else moves
    return moves[old][0] if old in moves else old


def check(ledger_rel="inventory/dir-migration-ledger.json"):
    """Return errors for ledger files that exist at neither the old nor the recorded new path."""
    try:
        moves = move_map()
    except (ValueError, KeyError, TypeError) as exc:
        return ["invalid relocation ledger: " + str(exc)]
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
