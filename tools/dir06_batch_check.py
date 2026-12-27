"""Verify the scoped DIR-06 test moves without running test bodies."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.dir06_followup_check import collect
from tools.test_inventory import SKIP_PY


def check(root=ROOT):
    ledger = json.loads((root / "inventory/dir06-batch-moves.json").read_text(encoding="utf8"))
    errors = []
    for entry in ledger["entries"]:
        old, new = (root / "tests" / entry[key] for key in ("old_path", "new_path"))
        if old.exists() or not new.is_file():
            errors.append("path: " + entry["old_path"])
            continue
        data = new.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != entry["sha256_after"]:
            errors.append("hash: " + entry["new_path"])
        if len(SKIP_PY.findall(data.decode("utf8"))) != entry["skip_markers"]:
            errors.append("skip markers: " + entry["new_path"])
        if collect(new) != entry["collection"]:
            errors.append("collection: " + entry["new_path"])
    return errors


if __name__ == "__main__":
    errors = check()
    print(json.dumps(dict(errors=errors, testsExecuted=False), ensure_ascii=False))
    raise SystemExit(bool(errors))
