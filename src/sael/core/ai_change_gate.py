"""EXT-138 candidate: run the existing deterministic check on an AI edit candidate in an isolated copy.

The candidate never touches the source project. The result is advisory evidence:
failures and not-run checks stay separate, and nothing here approves or applies a change.
"""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKIP_DIRS = {".git", ".sael-cache", ".sael-workbench", "__pycache__"}
MAX_FILES = 20000
# Checks named by the contract that have no registered runner yet; they can never be silently dropped.
UNREGISTERED_CHECKS = ("rtl_compile", "lint", "simulation", "formal", "independent_review")


def _files(root):
    out = {}
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        if any((Path(base) / d).is_symlink() for d in dirs):
            raise ValueError('symlink directory in project')
        for name in sorted(names):
            path = Path(base) / name
            if path.is_symlink():
                raise ValueError("symlink in project: " + path.relative_to(root).as_posix())
            out[path.relative_to(root).as_posix()] = path
            if len(out) > MAX_FILES:
                raise ValueError("too many files")
    return out


def _file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_digests(root):
    return {rel: _file_digest(p) for rel, p in _files(root).items()}


def tree_digest(digests):
    return hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()


def _safe_rel(root, rel):
    if not isinstance(rel, str) or not rel or "\\" in rel or rel.startswith("/") or ":" in rel:
        raise ValueError(f"invalid candidate path: {rel!r}")
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts) or parts[0] in SKIP_DIRS:
        raise ValueError(f"invalid candidate path: {rel!r}")
    target = (root / rel).resolve()
    if root.resolve() not in target.parents:
        raise ValueError(f"candidate path escapes the project: {rel!r}")
    return target


def _run_check(copy, timeout):
    here = RESOURCE_ROOT
    cmd = [sys.executable, str(here / "sael.py"), "--project", str(copy), "--format", "json", "check"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, text=True, encoding="utf8")
    except subprocess.TimeoutExpired:
        return dict(status="timeout", command=cmd[1:], exitCode=None, diagnostics=[])
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict) or proc.returncode not in (0, 1, 2):
        return dict(status="unknown", command=cmd[1:], exitCode=proc.returncode, diagnostics=[],
                    stderr=proc.stderr[-500:])
    diagnostics = sorted(data.get("diagnostics", []), key=lambda d: json.dumps(d, sort_keys=True, ensure_ascii=True))
    fatal = proc.returncode == 2 or "error" in data
    blocking = [d for d in diagnostics if d.get("blocking") or d.get("severity") == "error"]
    status = "fail" if blocking or fatal or proc.returncode == 1 else "pass"
    result = dict(status=status, checkerVersion="sael-check-order-v1", command=cmd[1:],
                  exitCode=proc.returncode, diagnostics=diagnostics,
                  summary=data.get("summary"))
    if "error" in data:
        result["error"] = data["error"]
    return result


def _key(d):
    return (d.get("ruleId"), d.get("entityId"), d.get("message"))


def gate_candidate(project, manifest, *, timeout=120):
    """Apply manifest {"allowedPaths": [...]?, "changes": [{"path", "op": write|delete, "content"?}]} to a copy."""
    project = Path(project).resolve()
    changes = manifest.get("changes") if isinstance(manifest, dict) else None
    if not isinstance(changes, list):
        raise ValueError("manifest needs a changes array")
    before = tree_digests(project)
    result = dict(schemaVersion=1, baseTreeDigest=tree_digest(before), sourceModified=False,
                  environment=dict(python=sys.version.split()[0], platform=sys.platform),
                  notRun=[dict(checkId=c, reason="no runner registered") for c in UNREGISTERED_CHECKS],
                  eligible=False)
    if changes:
        allowed = manifest.get('allowedPaths')
        if not isinstance(allowed, list) or not allowed or any(not isinstance(p, str) or not p for p in allowed):
            result.update(status='blocked', reason='trusted allowed paths required')
            return result
        if manifest.get('baseTreeDigest') != result['baseTreeDigest']:
            result.update(status='stale', reason='base tree digest missing or changed')
            return result
    with tempfile.TemporaryDirectory(prefix="sael-gate-") as tmp:
        copy = Path(tmp) / "candidate"
        shutil.copytree(project, copy, ignore=lambda _d, names: [n for n in names if n in SKIP_DIRS])
        base = _run_check(copy, timeout)
        result["baseline"] = {k: v for k, v in base.items() if k != "diagnostics"}
        if base["status"] != "pass":
            result["status"] = "incomplete"
            result["reason"] = "baseline check is not passing; candidate cannot be compared"
            return _finish(result, project, before)
        allowed = manifest.get("allowedPaths")
        for item in changes:
            if not isinstance(item, dict) or item.get("op") not in ("write", "delete"):
                raise ValueError("each change needs op write or delete")
            target = _safe_rel(copy, item.get("path"))
            if allowed is not None and not any(item["path"] == a or item["path"].startswith(a.rstrip("/") + "/")
                                               for a in allowed):
                result["status"] = "blocked"
                result["reason"] = "change outside declared scope: " + item["path"]
                return _finish(result, project, before)
            if item["op"] == "delete":
                if target.is_file():
                    target.unlink()
            else:
                if not isinstance(item.get("content"), str):
                    raise ValueError("write needs string content")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(item["content"].encode("utf8"))
        after = tree_digests(copy)
        changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
        result["changedPaths"] = changed
        result["candidateTreeDigest"] = tree_digest(after)
        if not changed:
            result["status"] = "no_change"
            return _finish(result, project, before)
        if allowed is not None and any(not any(p == a or p.startswith(a.rstrip("/") + "/") for a in allowed)
                                       for p in changed):
            result["status"] = "blocked"
            result["reason"] = "actual diff leaves declared scope"
            return _finish(result, project, before)
        run = _run_check(copy, timeout)
        known = {_key(d) for d in base["diagnostics"]}
        new = [d for d in run["diagnostics"] if _key(d) not in known]
        result["check"] = dict(checkId="sael-check", **{k: v for k, v in run.items() if k != "diagnostics"},
                               newDiagnostics=new)
        if run["status"] in ("timeout", "unknown"):
            result["status"] = "incomplete"
        elif run["status"] == "fail":
            result["status"] = "blocked"
        else:
            result["status"] = "needs_review"
    return _finish(result, project, before)


def _finish(result, project, before):
    result["sourceModified"] = tree_digests(project) != before
    if result["sourceModified"]:
        result["status"] = "stale"
    return result


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    if len(sys.argv) != 3:
        sys.exit("usage: ai_change_gate.py PROJECT_DIR MANIFEST.json")
    out = gate_candidate(sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf8")))
    print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    sys.exit(0 if out["status"] == "needs_review" else 1)
