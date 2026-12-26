"""Verify locally supplied GUI run evidence without exposing its contents."""
import argparse
import hashlib
import json
from pathlib import Path
import re

DIGEST_FIELDS = ("logDigest", "screenshotDigest", "traceDigest")


def verify_run_evidence(runs, root):
    """Check evidenceFiles mappings against the digest fields in each run.

    Paths are relative to the explicitly supplied evidence root. No network
    requests are made and evidence contents are never included in the report.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("evidence root must be a directory")
    results = []
    for run in runs:
        errors = []
        files = run.get("evidenceFiles") or {}
        if not isinstance(files, dict):
            files = {}
            errors.append("INVALID_EVIDENCE_FILES")
        for field in DIGEST_FIELDS:
            digest = run.get(field)
            if not digest:
                continue
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                errors.append(field + ":INVALID_DIGEST")
                continue
            name = files.get(field)
            if not isinstance(name, str) or not name or Path(name).is_absolute():
                errors.append(field + ":RELATIVE_PATH_REQUIRED")
                continue
            try:
                path = (root / name).resolve(strict=True)
                if not path.is_relative_to(root) or not path.is_file():
                    errors.append(field + ":OUTSIDE_ROOT_OR_NOT_FILE")
                    continue
                h = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        h.update(block)
                if h.hexdigest() != digest:
                    errors.append(field + ":DIGEST_MISMATCH")
            except (OSError, ValueError, RuntimeError):
                errors.append(field + ":UNAVAILABLE")
        if run.get("result") == "PASS" and not any(run.get(f) for f in DIGEST_FIELDS):
            errors.append("PASS_WITHOUT_EVIDENCE")
        results.append(dict(runId=run.get("runId"), errors=errors))
    return dict(status="BLOCKED" if not results or any(r["errors"] for r in results) else "VERIFIED",
                runs=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    result = verify_run_evidence(data.get("runs", []), args.root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "VERIFIED" else 1)
