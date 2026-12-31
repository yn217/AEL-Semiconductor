"""Pre-change scope manifest and diff check (docs/ai-change-gate-contract.md sections 2-3, EXT-137 candidate).

Records declared targets, input versions, required evidence and non-targets before editing,
then classifies an independently obtained diff. It never reports approval or eligibility.
"""
import hashlib
import json
import stat
import posixpath
from pathlib import Path

SCHEMA = "change-scope-manifest/0"


def normalize_path(path):
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise ValueError(f"invalid path: {path!r}")
    if path.startswith("/") or (len(path) > 1 and path[1] == ":"):
        raise ValueError(f"absolute path not allowed: {path!r}")
    norm = posixpath.normpath(path)
    if norm == "." or norm == ".." or norm.startswith("../"):
        raise ValueError(f"path escapes root: {path!r}")
    return norm


def file_version(root, path):
    """sha256 of a regular file under root; symlinks and escapes are rejected."""
    rel = normalize_path(path)
    root = Path(root)
    full = root / rel
    cur = root
    for part in Path(rel).parts:
        cur = cur / part
        if cur.is_symlink() or (cur.exists() and
                getattr(cur.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError(f"symlink not allowed: {rel}")
    if not full.is_file():
        raise ValueError(f"not a regular file: {rel}")
    digest = hashlib.sha256()
    with full.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _under(path, entries):
    return any(path == e or path.startswith(e.rstrip("/") + "/") for e in entries)


def build_manifest(base_commit, targets, *, required_evidence=(), non_targets=()):
    """targets: [{"path", "version"}]. Returns manifest with status contract_ready or blocked."""
    problems = []
    if not isinstance(base_commit, str) or not base_commit:
        problems.append({"code": "base_missing"})
    seen, items = set(), []
    for t in targets:
        try:
            p = normalize_path(t.get("path"))
        except ValueError as e:
            problems.append({"code": "invalid_path", "detail": str(e)})
            continue
        if p in seen:
            problems.append({"code": "duplicate_target", "path": p})
            continue
        seen.add(p)
        if not t.get("version"):
            problems.append({"code": "version_missing", "path": p})
        items.append({"path": p, "version": t.get("version")})
    if not items:
        problems.append({"code": "no_targets"})
    evidence, excluded, evidence_paths = [], [], set()
    for e in required_evidence:
        try:
            p = normalize_path(e.get("path"))
        except ValueError as ex:
            problems.append({"code": "invalid_path", "detail": str(ex)})
            continue
        if not e.get("version"):
            problems.append({"code": "evidence_version_missing", "path": p})
        if p in evidence_paths:
            problems.append({"code": "duplicate_evidence", "path": p})
            continue
        evidence_paths.add(p)
        evidence.append({"path": p, "version": e.get("version"), "reason": e.get("reason"),
                         "sourceRef": e.get("sourceRef")})
    for n in non_targets:
        try:
            excluded.append(normalize_path(n))
        except ValueError as ex:
            problems.append({"code": "invalid_path", "detail": str(ex)})
    for p in sorted(seen):
        if _under(p, excluded):
            problems.append({"code": "target_in_non_target", "path": p})
    body = {"schema": SCHEMA, "baseCommit": base_commit,
            "targets": sorted(items, key=lambda i: i["path"]),
            "requiredEvidence": sorted(evidence, key=lambda i: i["path"]),
            "nonTargets": sorted(set(excluded))}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False,
                                       separators=(",", ":")).encode()).hexdigest()
    return dict(body, contractDigest=digest, status="blocked" if problems else "contract_ready",
                problems=problems)


def check_changes(manifest, current_base, changes):
    """changes: [{"path", "kind"}] from an independently taken diff; kind in added/modified/deleted/renamed/unparsed.
    Renames may carry "oldPath". Returns scope status: in_scope, no_change, blocked, stale, unknown, invalid."""
    if manifest.get("status") != "contract_ready":
        return {"status": "invalid", "violations": [], "unknown": []}
    if current_base != manifest["baseCommit"]:
        return {"status": "stale", "violations": [], "unknown": []}
    allowed = {t["path"] for t in manifest["targets"]}
    violations, unknown, touched = [], [], 0
    for c in changes:
        kind = c.get("kind")
        paths = []
        for key in ("path", "oldPath"):
            if c.get(key) is None:
                continue
            try:
                paths.append(normalize_path(c[key]))
            except ValueError:
                unknown.append({"path": c.get(key), "reason": "invalid_path"})
        if kind not in ("added", "modified", "deleted", "renamed"):
            unknown.append({"path": c.get("path"), "reason": kind or "unparsed"})
            continue
        touched += 1
        for p in paths:
            if _under(p, manifest["nonTargets"]):
                violations.append({"path": p, "reason": "non_target"})
            elif p not in allowed:
                violations.append({"path": p, "reason": "outside_declared_scope"})
    if violations:
        status = "blocked"
    elif unknown:
        status = "unknown"
    elif touched == 0:
        status = "no_change"
    else:
        status = "in_scope"
    return {"status": status, "violations": violations, "unknown": unknown}


def verify_inputs(manifest, root, current_base):
    """Recheck the pinned contract and only its declared target/evidence files."""
    if not isinstance(manifest, dict) or manifest.get('status') != 'contract_ready':
        return dict(status='invalid', problems=['manifest_missing'])
    rebuilt = build_manifest(manifest.get('baseCommit'), manifest.get('targets', ()),
                             required_evidence=manifest.get('requiredEvidence', ()),
                             non_targets=manifest.get('nonTargets', ()))
    if rebuilt['status'] != 'contract_ready' or rebuilt['contractDigest'] != manifest.get('contractDigest'):
        return dict(status='invalid', problems=['contract_digest_or_scope_invalid'])
    if current_base != rebuilt['baseCommit']:
        return dict(status='stale', problems=['base_changed'])
    problems = []
    for item in rebuilt['targets'] + rebuilt['requiredEvidence']:
        try:
            actual = file_version(root, item['path'])
        except (ValueError, OSError):
            problems.append(dict(path=item['path'], reason='input_unavailable'))
            continue
        if actual != item['version']:
            problems.append(dict(path=item['path'], reason='version_changed'))
    return dict(status='stale' if problems else 'verified', problems=problems)
