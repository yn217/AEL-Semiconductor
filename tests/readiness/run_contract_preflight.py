"""Candidate preflight only. No runner execution or product acceptance."""
import argparse
import hashlib
import json
from pathlib import Path

def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def check(root, plan):
    root = root.resolve()
    rows = []
    seen = set()
    for runner in plan["runners"]:
        path = runner["path"]
        errors = []
        if path in seen:
            errors.append("duplicate_runner")
        seen.add(path)
        for entry in [runner, *runner["inputs"]]:
            p = root / entry["path"]
            try:
                if Path(entry["path"]).is_absolute() or not p.resolve().is_relative_to(root):
                    errors.append("outside_root:" + entry["path"])
                elif not p.is_file():
                    errors.append("missing:" + entry["path"])
                elif blob(p.read_bytes()) != entry["blob"]:
                    errors.append("blob_mismatch:" + entry["path"])
            except OSError:
                errors.append("unreadable:" + entry["path"])
        rows.append({"path": path, "preflight": "blocked" if errors else "direct_inputs_match",
                     "errors": errors, "executionStatus": "not_run",
                     "productAcceptance": False})
    return rows

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args()
    rows = check(args.root, json.loads(args.plan.read_text(encoding="utf-8")))
    print(json.dumps({"scope": "direct inputs only", "runners": rows}, indent=2))
    return int(any(row["errors"] for row in rows))

if __name__ == "__main__":
    raise SystemExit(main())
