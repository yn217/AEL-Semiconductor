"""BackupManifest candidate checks (docs/98 8.1). Reads a manifest only; never copies or restores files."""

from sael.project.resources import RESOURCE_ROOT
import json
import re
from datetime import datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

SCHEMA = RESOURCE_ROOT / "contracts/schemas/backup-recovery-candidate.schema.json"
KINDS = frozenset({"source", "sidecar", "review", "evidence", "config"})
TOP = ("backupId", "formatVersion", "createdAt", "projectId", "snapshotRefs",
       "schemaVersions", "files", "excludedRefs", "scopeDigest")
FILE_KEYS = frozenset({"relativePath", "kind", "byteLength", "sha256", "required", "bundled"})
EXCLUDE_REASONS = frozenset({"secret", "credential", "cache", "derived-index",
                             "secret-default-exclude", "dirty-excluded", "missing-optional"})
SHA = re.compile(r"[a-f0-9]{64}\Z")
# Default exclusions: secrets, credentials, caches must not appear in files[].
SENSITIVE = re.compile(
    r"(^|/)(\.env(\..*)?|[^/]*\.(pem|key|pfx|p12)|id_(rsa|ed25519)|credentials?(\.[^/]*)?|secrets?(\.[^/]*)?"
    r"|provider-config\.json|\.netrc|__pycache__|\.cache|\.sael-cache|\.git|node_modules)(/|$)", re.I)


def load_schema():
    return json.loads(SCHEMA.read_text(encoding="utf8"))


def _f(findings, code, path, detail=""):
    findings.append({"code": code, "path": path, "detail": detail})


def _bad_path(p):
    if not isinstance(p, str) or not p or "\\" in p or "\x00" in p:
        return True
    posix, windows = PurePosixPath(p), PureWindowsPath(p)
    return (not posix.parts or posix.as_posix() != p or posix.is_absolute() or windows.is_absolute()
            or bool(windows.drive) or ':' in p or '..' in posix.parts
            or any(PureWindowsPath(part).is_reserved() for part in posix.parts))


def check_manifest(m):
    """Return {findings, restorability, scopeDigest}. restorability: full | reference_only | unknown.

    scopeDigest derivation is not specified in docs/98, so it is format-checked only.
    """
    f = []
    out = {"findings": f, "restorability": "unknown", "scopeDigest": "unverified"}
    if not isinstance(m, dict):
        _f(f, "not_object", "$")
        return out
    for k in TOP:
        if k not in m:
            _f(f, "missing_field", k)
    for k in m:
        if k not in TOP and k not in ("profileId", "dirtySources"):
            _f(f, "unknown_field", k)
    for k in ("backupId", "projectId"):
        if k in m and (not isinstance(m[k], str) or not m[k]):
            _f(f, "bad_value", k)
    version = m.get("formatVersion")
    if not ((isinstance(version, str) and version) or (type(version) is int and version >= 1)):
        _f(f, "bad_value", "formatVersion")
    if "profileId" in m and not (isinstance(m["profileId"], str) and m["profileId"]):
        _f(f, "bad_value", "profileId")
    if "dirtySources" in m and (not isinstance(m["dirtySources"], list)
                                or any(_bad_path(p) for p in m["dirtySources"])):
        _f(f, "bad_value", "dirtySources")
    if "createdAt" in m:
        try:
            datetime.fromisoformat(str(m["createdAt"]).replace("Z", "+00:00"))
        except ValueError:
            _f(f, "bad_value", "createdAt", "not ISO 8601")
    if "scopeDigest" in m and not (isinstance(m["scopeDigest"], str) and SHA.match(m["scopeDigest"])):
        _f(f, "bad_value", "scopeDigest")
    sv = m.get("schemaVersions")
    if "schemaVersions" in m and (not isinstance(sv, dict) or not sv
                                  or not all(isinstance(v, str) and v for v in sv.values())):
        _f(f, "bad_value", "schemaVersions")

    refs = m.get("snapshotRefs")
    if "snapshotRefs" in m and (not isinstance(refs, list) or not refs):
        _f(f, "bad_value", "snapshotRefs")
        refs = []
    git_only = bool(refs)
    for i, r in enumerate(refs or []):
        p = f"snapshotRefs[{i}]"
        if not isinstance(r, dict) or r.get("kind") not in ("git-commit", "snapshot") or not r.get("ref"):
            _f(f, "bad_value", p)
            continue
        if r["kind"] != "git-commit":
            git_only = False
        if not isinstance(r.get("dirty"), bool):
            _f(f, "dirty_state_unspecified", p, "dirty must be true/false; unknown is not assumed clean")

    files = m.get("files")
    if "files" in m and not isinstance(files, list):
        _f(f, "bad_value", "files")
        files = []
    files = files or []
    seen, partial = set(), False
    for i, e in enumerate(files):
        p = f"files[{i}]"
        if not isinstance(e, dict):
            _f(f, "bad_value", p)
            continue
        for k in ("relativePath", "kind", "byteLength", "sha256", "required"):
            if k not in e:
                _f(f, "missing_field", f"{p}.{k}")
        for k in e:
            if k not in FILE_KEYS:
                _f(f, "unknown_field", f"{p}.{k}")
        rp = e.get("relativePath")
        if "relativePath" in e:
            if _bad_path(rp):
                _f(f, "unsafe_path", p, str(rp))
            else:
                if rp.casefold() in seen:
                    _f(f, "duplicate_path", p, rp)
                seen.add(rp.casefold())
                if SENSITIVE.search(rp):
                    _f(f, "sensitive_file_included", p, rp)
        if "kind" in e and (not isinstance(e["kind"], str) or e["kind"] not in KINDS):
            _f(f, "bad_kind", p, str(e["kind"]))
        if "byteLength" in e and (type(e["byteLength"]) is not int or e["byteLength"] < 0):
            _f(f, "bad_value", f"{p}.byteLength")
        if "sha256" in e and not (isinstance(e["sha256"], str) and SHA.match(e["sha256"])):
            _f(f, "bad_value", f"{p}.sha256")
        if "required" in e and not isinstance(e["required"], bool):
            _f(f, "bad_value", f"{p}.required")
        if "bundled" in e and not isinstance(e["bundled"], bool):
            _f(f, "bad_value", f"{p}.bundled")
        elif e.get("bundled") is False and e.get("required") is not False:
            partial = True

    ex = m.get("excludedRefs")
    if "excludedRefs" in m and not isinstance(ex, list):
        _f(f, "bad_value", "excludedRefs")
    for i, e in enumerate(ex if isinstance(ex, list) else []):
        if (not isinstance(e, dict) or not isinstance(e.get("ref"), str) or not e["ref"]
                or not isinstance(e.get("reason"), str) or e["reason"] not in EXCLUDE_REASONS):
            _f(f, "bad_value", f"excludedRefs[{i}]")

    # A commit describes the committed tree, not the working-tree bytes. Account
    # for each declared dirty path using bundled content or an explicit exclusion.
    dirty = m.get('dirtySources')
    if isinstance(dirty, list) and all(not _bad_path(p) for p in dirty):
        bundled = {e['relativePath'].casefold() for e in files if isinstance(e, dict)
                   and not _bad_path(e.get('relativePath')) and e.get('bundled') is not False}
        excluded = {e['ref'].casefold() for e in ex if isinstance(e, dict)
                    and isinstance(e.get('ref'), str) and isinstance(e.get('reason'), str)
                    and e['reason'] in EXCLUDE_REASONS} if isinstance(ex, list) else set()
        for path in dirty:
            if path.casefold() in bundled:
                if path.casefold() in excluded:
                    _f(f, 'dirty_source_conflict', 'dirtySources', path)
                continue
            if path.casefold() in excluded:
                partial = True
                _f(f, 'dirty_source_excluded', 'dirtySources', path)
            else:
                _f(f, 'dirty_source_not_accounted', 'dirtySources', path)
    elif dirty is None and any(isinstance(r, dict) and r.get('kind') == 'git-commit'
                               and r.get('dirty') is True for r in refs or []):
        _f(f, 'dirty_scope_unspecified', 'dirtySources', 'Git does not include working-tree changes')

    if git_only and not any(isinstance(e, dict) and e.get("bundled") is not False for e in files):
        _f(f, "git_commit_only", "snapshotRefs", "a git commit alone is not a backup of dirty files or external evidence")
    elif not files:
        _f(f, 'empty_backup_scope', 'files', 'no files are available for restoration')
    if partial and not any(x['code'] not in ('dirty_source_excluded',) for x in f):
        if any(isinstance(e, dict) and e.get('bundled') is False and e.get('required') is not False for e in files):
            _f(f, "originals_not_bundled", "files", "required file(s) are external references; originals not included")
        out["restorability"] = "reference_only"
    elif not f:
        out["restorability"] = "full"
    return out
