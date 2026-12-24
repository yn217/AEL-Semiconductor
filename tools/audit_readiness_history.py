#!/usr/bin/env python3
"""Verify historical detail anchors against pinned Git blobs and report HEAD drift."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)


def audit(root):
    overlay = json.loads((root / "docs/readiness-detail-obligations.json").read_text(encoding="utf-8"))
    errors, drift, sources = [], [], {}
    baseline = overlay["baselineCommit"]
    for path, pin in overlay["sourceBlobs"].items():
        try:
            baseline_pin = git(root, "rev-parse", f"{baseline}:{path}").decode().strip()
            if baseline_pin != pin:
                errors.append(f"baseline pin mismatch: {path}")
                continue
            data = git(root, "cat-file", "blob", pin)
            sources[path] = data.decode("utf-8").splitlines()
            try:
                head = git(root, "rev-parse", f"HEAD:{path}").decode().strip()
            except subprocess.CalledProcessError:
                head = None
            if head != pin:
                drift.append(path)
        except (subprocess.CalledProcessError, UnicodeError):
            errors.append(f"unavailable baseline source: {path}")
    count = 0
    for obligation in overlay["obligations"]:
        for anchor in obligation["sources"]:
            count += 1
            lines = sources.get(anchor["path"], [])
            start, end = anchor["startLine"], anchor["endLine"]
            if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines):
                errors.append(f"invalid range: {obligation['id']}")
                continue
            digest = hashlib.sha256("\n".join(lines[start-1:end]).encode("utf-8")).hexdigest()
            if digest != anchor["excerptSha256"]:
                errors.append(f"excerpt mismatch: {obligation['id']}")
    return {"historicalStatus": "FAIL" if errors else "PASS", "formalReadiness": "NOT_READY",
            "anchorsChecked": count, "headDrift": sorted(drift), "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    report = audit(args.root)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return int(report["historicalStatus"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
