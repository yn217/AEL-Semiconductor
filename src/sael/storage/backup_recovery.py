"""Backup creation (docs/98 8.2) and restore (docs/98 8.3).

A created backup keeps files under ``files/``; restore also accepts files directly
below the backup directory. Steps needing other modules (94 migration, reindex,
comparison, snapshot backup) are injected callables; a missing one yields
"unknown", never a pass.
"""
import fnmatch
import contextlib
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import time
import shutil
import subprocess
import uuid

from project_write_lock import WriteBusy, publication_lock
from source_index import Changed

KINDS = ("source", "sidecar", "review", "evidence", "config")
SECRET_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "provider-config.json", ".netrc",
                   "*credential*", "*secret*", "*token*", "id_rsa*", "id_ed25519*")
BACKUP_ID = re.compile(r"BKP-[a-f0-9]{32}\Z")
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
DERIVED_KIND = "index"


class BackupError(Changed):
    """The backup was refused or failed; no valid backup was produced."""


class InputChanged(BackupError):
    """An input changed while the backup was being created."""


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_secret(relative):
    parts = [part.lower() for part in PurePosixPath(relative).parts]
    return any(part in (".cache", ".sael-cache", "__pycache__", "node_modules", ".git")
               or any(fnmatch.fnmatch(part, pattern) for pattern in SECRET_PATTERNS)
               or part.startswith(("credentials.", "secrets."))
               for part in parts)


def _resolve(root, relative):
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise BackupError("Invalid relative path: %r" % (relative,))
    pure = PurePosixPath(relative)
    if (not pure.parts or pure.as_posix() != relative or pure.is_absolute() or ".." in pure.parts
            or ":" in relative or "\x00" in relative or any(PureWindowsPath(p).is_reserved() for p in pure.parts)):
        raise BackupError("Path escapes project root: " + relative)
    path = root / pure
    if any(p.is_symlink() for p in (path, *path.parents) if p != root.parent) or not path.resolve().is_relative_to(root.resolve()):
        raise BackupError("Path escapes project root: " + relative)
    return path


def _is_remote(path):
    text = str(path)
    return text.startswith("\\\\") or text.startswith("//")


def _git_dirty(root, paths):
    """Read the worktree state for the requested scope when it is a Git root."""
    root = root.resolve()
    if not any((p / ".git").exists() for p in (root, *root.parents)):
        return set()
    if not paths:
        return set()
    dirty = set()
    try:
        prefix = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-prefix"],
                                capture_output=True, check=True, timeout=30).stdout.decode("utf-8").rstrip("\r\n")
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise BackupError("Cannot establish Git worktree scope") from exc
    for offset in range(0, len(paths), 100):
        batch = paths[offset:offset + 100]
        try:
            result = subprocess.run(["git", "-C", str(root), "--literal-pathspecs", "status",
                                     "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--ignored=traditional",
                                     "--", *batch], capture_output=True, check=True, timeout=30)
            for row in result.stdout.split(b"\0"):
                if row:
                    path = row[3:].decode("utf-8")
                    if path.startswith(prefix):
                        dirty.add(path[len(prefix):])
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise BackupError("Cannot establish Git worktree state") from exc
    return dirty


def plan_backup(project, entries, destination, include_dirty=None, include_secrets=False, external_refs=()):
    """Present scope and capacity. Nothing is written. Unknown facts stay None/'unknown'."""
    root = Path(project)
    destination = Path(destination)
    entries = list(entries)
    paths = [e["path"] for e in entries if isinstance(e.get("path"), str)
             and not _is_secret(e["path"]) and not Path(e["path"]).is_absolute()]
    try:
        git_dirty, git_error = _git_dirty(root, paths), None
    except BackupError as exc:
        git_dirty, git_error = set(), str(exc)
    files, excluded, problems, dirty_sources, seen = [], [], [git_error] if git_error else [], [], set()
    for entry in entries:
        relative, kind = entry.get("path"), entry.get("kind")
        required = bool(entry.get("required", True))
        dirty = bool(entry.get("dirty", False)) or (isinstance(relative, str) and relative in git_dirty)
        if kind not in KINDS:
            problems.append("Unknown kind for %s: %r" % (relative, kind))
            continue
        try:
            path = _resolve(root, relative)
        except BackupError as exc:
            problems.append(str(exc))
            continue
        if relative.casefold() in seen:
            problems.append("Duplicate path: " + relative)
            continue
        seen.add(relative.casefold())
        if dirty:
            dirty_sources.append(relative)
        if _is_secret(relative) and not include_secrets:
            excluded.append(dict(ref=relative, reason="secret-default-exclude"))
            continue
        if dirty and include_dirty is None:
            problems.append("Dirty source needs an explicit include decision: " + relative)
            continue
        if dirty and not include_dirty:
            excluded.append(dict(ref=relative, reason="dirty-excluded"))
            continue
        if not path.is_file():
            if required:
                problems.append("Required file is missing: " + relative)
            else:
                excluded.append(dict(ref=relative, reason="missing-optional"))
            continue
        files.append(dict(relativePath=relative, kind=kind, byteLength=path.stat().st_size, required=required))
    references = []
    for ref in external_refs:
        if not isinstance(ref, dict):
            problems.append("Invalid external reference")
            continue
        relative, kind = ref.get("relativePath"), ref.get("kind")
        if (_safe_relative(relative) is None or kind not in KINDS
                or type(ref.get("byteLength")) is not int or ref["byteLength"] < 0
                or not isinstance(ref.get("sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", ref["sha256"])
                or type(ref.get("required")) is not bool):
            problems.append("Invalid external reference: " + str(relative))
            continue
        if relative.casefold() in seen or _is_secret(relative):
            problems.append("Duplicate or sensitive external reference: " + relative)
            continue
        seen.add(relative.casefold())
        references.append(dict(relativePath=relative, kind=kind, byteLength=ref["byteLength"],
                               sha256=ref["sha256"], required=ref["required"], bundled=False))
    if not files and not references:
        problems.append("Backup scope contains no files or external references")
    total = sum(item["byteLength"] for item in files)
    try:
        probe = destination
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        free = shutil.disk_usage(probe).free
    except OSError:
        free = None
    return dict(files=files, externalRefs=references, excludedRefs=excluded, dirtySources=sorted(dirty_sources), totalBytes=total, freeBytes=free,
                capacity="unknown" if free is None else ("sufficient" if free >= total else "insufficient"),
                destinationConfidentiality="remote-unconfirmed" if _is_remote(destination) else "unknown",
                problems=problems, ok=not problems)


def create_backup(project, entries, destination, destination_approved=False, include_dirty=None,
                  include_secrets=False, project_id="unknown", snapshot_refs=(), schema_versions=None,
                  profile_id=None, free_bytes=None, external_refs=()):
    """Create a backup, or raise leaving no valid backup. Returns the manifest."""
    root = Path(project)
    destination = Path(destination)
    entries, external_refs = list(entries), list(external_refs)
    plan = plan_backup(root, entries, destination, include_dirty, include_secrets, external_refs)
    if free_bytes is not None:
        plan["freeBytes"] = free_bytes
        plan["capacity"] = "sufficient" if free_bytes >= plan["totalBytes"] else "insufficient"
    if not plan["ok"]:
        raise BackupError("; ".join(plan["problems"]))
    if not destination_approved:
        raise BackupError("Destination confidentiality is unconfirmed (docs/97); approval is required")
    if _is_remote(destination) or _is_remote(destination.resolve()):
        raise BackupError("Remote destination is not sent to without explicit external-transfer consent")
    if plan["capacity"] != "sufficient":
        raise BackupError("Destination capacity is %s (need %d bytes)" % (plan["capacity"], plan["totalBytes"]))
    backup_id = "BKP-" + uuid.uuid4().hex
    staging = destination / (".staging-" + backup_id)
    final = destination / backup_id
    def check_scope():
        current = plan_backup(root, entries, destination, include_dirty, include_secrets, external_refs)
        fields = ("files", "externalRefs", "excludedRefs", "dirtySources")
        if not current["ok"] or any(current[f] != plan[f] for f in fields):
            raise InputChanged("Backup scope changed after planning")

    try:
        with publication_lock(root):
            check_scope()
            before = {}
            for item in plan["files"]:
                relative = item["relativePath"]
                source = _resolve(root, relative)
                if source.stat().st_size != item["byteLength"]:
                    raise InputChanged("Input size changed after planning: " + relative)
                before[relative] = _sha256(source)
            staging.mkdir(parents=True)
            files = []
            for item in plan["files"]:
                relative = item["relativePath"]
                target = staging / "files" / PurePosixPath(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(_resolve(root, relative), target)
                files.append(dict(item, sha256=before[relative]))
            files.extend(plan["externalRefs"])
            manifest = dict(
                backupId=backup_id, formatVersion=FORMAT_VERSION, projectId=project_id,
                createdAt=datetime.now(timezone.utc).isoformat(),
                snapshotRefs=list(snapshot_refs), schemaVersions=dict(schema_versions or {"backupManifest": "1"}),
                files=files, excludedRefs=plan["excludedRefs"], dirtySources=plan["dirtySources"],
                scopeDigest=hashlib.sha256(json.dumps(
                    [(f["relativePath"], f["kind"], f["sha256"]) for f in files]).encode()).hexdigest())
            if not manifest["snapshotRefs"]:
                manifest["snapshotRefs"] = [dict(kind="snapshot", ref=manifest["scopeDigest"],
                                                 dirty=bool(plan["dirtySources"]))]
            if profile_id is not None:
                manifest["profileId"] = profile_id
            for item in files:
                if item.get("bundled") is False:
                    continue
                relative = item["relativePath"]
                if _sha256(staging / "files" / PurePosixPath(relative)) != item["sha256"]:
                    raise InputChanged("Staged copy differs from the pinned input: " + relative)
                if _sha256(_resolve(root, relative)) != item["sha256"]:
                    raise InputChanged("Input changed during backup: " + relative)
            tmp = staging / (MANIFEST + ".tmp")
            with open(tmp, "w", encoding="utf-8") as stream:
                stream.write(json.dumps(manifest, ensure_ascii=False, indent=1))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, staging / MANIFEST)
            try:
                persisted = json.loads((staging / MANIFEST).read_text(encoding="utf-8"))
            except (ValueError, OSError) as exc:
                raise BackupError("Staged manifest is unreadable") from exc
            if persisted != manifest:
                raise BackupError("Staged manifest differs from the pinned manifest")
            issues = _verify_contents(staging, persisted)
            if issues:
                raise BackupError("Staged backup verification failed: " + "; ".join(issues))
            for item in files:
                if item.get("bundled") is False:
                    continue
                if _sha256(_resolve(root, item["relativePath"])) != item["sha256"]:
                    raise InputChanged("Input changed before publication: " + item["relativePath"])
            check_scope()
            os.replace(staging, final)
            return manifest
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_backup(backup_dir):
    """Return (valid, issues). Missing manifest (interrupted backup) is never valid."""
    backup_dir = Path(backup_dir)
    if (not BACKUP_ID.fullmatch(backup_dir.name) or backup_dir.is_symlink()
            or (backup_dir / MANIFEST).is_symlink()):
        return False, ["Not a finalized backup directory"]
    try:
        manifest = json.loads((backup_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, ["Manifest is missing or unreadable"]
    if not isinstance(manifest, dict) or manifest.get("formatVersion") != FORMAT_VERSION \
            or manifest.get("backupId") != backup_dir.name or not isinstance(manifest.get("files"), list):
        return False, ["Manifest version or identity is unsupported"]
    issues = _verify_contents(backup_dir, manifest)
    return not issues, issues


def _verify_contents(backup_dir, manifest):
    """Verify both staged and finalized copies against the persisted manifest."""
    issues = []
    refs = manifest.get("snapshotRefs")
    versions = manifest.get("schemaVersions")
    if (not isinstance(refs, list) or not refs or any(not isinstance(r, dict)
            or r.get("kind") not in ("snapshot", "git-commit") or not isinstance(r.get("ref"), str)
            or not r["ref"] or type(r.get("dirty")) is not bool for r in refs)):
        issues.append("invalid snapshot references")
    if (not isinstance(versions, dict) or not versions
            or any(not isinstance(v, str) or not v for v in versions.values())):
        issues.append("invalid schema versions")
    if not isinstance(manifest.get("excludedRefs"), list):
        issues.append("invalid excluded references")
    seen = set()
    for item in manifest["files"]:
        try:
            relative = item["relativePath"]
            if (item.get("kind") not in KINDS or type(item.get("byteLength")) is not int
                    or item["byteLength"] < 0 or type(item.get("required")) is not bool
                    or ("bundled" in item and type(item["bundled"]) is not bool)
                    or not isinstance(item.get("sha256"), str)
                    or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])):
                issues.append("malformed file entry")
                continue
            if relative.casefold() in seen:
                issues.append("duplicate path: " + relative)
                continue
            seen.add(relative.casefold())
            if item.get("bundled") is False:
                if _safe_relative(relative) is None or _is_secret(relative):
                    issues.append("invalid external reference: " + str(relative))
                continue
            path = _resolve(backup_dir / "files", relative)
            if not path.is_file():
                issues.append("missing: " + relative)
            elif path.stat().st_size != item["byteLength"] or _sha256(path) != item["sha256"]:
                issues.append("hash mismatch: " + relative)
        except (KeyError, TypeError, AttributeError, BackupError, OSError):
            issues.append("malformed file entry")
    try:
        scope = [(f["relativePath"], f["kind"], f["sha256"]) for f in manifest["files"]]
        if hashlib.sha256(json.dumps(scope).encode()).hexdigest() != manifest.get("scopeDigest"):
            issues.append("scope digest mismatch")
    except (KeyError, TypeError):
        issues.append("malformed scope")
    return issues


def _stored(backup_dir, rel):
    relative = rel.as_posix()
    nested = _resolve(backup_dir / "files", relative)
    return nested if nested.is_file() else _resolve(backup_dir, relative)


def _safe_relative(text):
    if not isinstance(text, str) or not text or chr(0) in text or chr(92) in text:
        return None
    path = Path(text)
    if (not path.parts or path.as_posix() != text or path.is_absolute() or path.drive or ":" in text
            or ".." in path.parts or any(PureWindowsPath(p).is_reserved() for p in path.parts)):
        return None
    return path


class RecoveryJournal:
    def __init__(self, path):
        self.path = Path(path)
        self.entries = []
        self.write_error = None

    def record(self, step, status, detail=None):
        entry = {"at": datetime.now(timezone.utc).isoformat(), "step": step,
                 "status": status}
        if detail is not None:
            entry["detail"] = detail
        self.entries.append(entry)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            self.write_error = str(exc)


def _load_manifest(backup_dir):
    if (not BACKUP_ID.fullmatch(backup_dir.name) or backup_dir.is_symlink()
            or (backup_dir / MANIFEST).is_symlink()):
        return None, "Not a finalized backup directory"
    try:
        manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"manifest unreadable: {exc}"
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        return None, "manifest lacks files[]"
    for key in ("backupId", "formatVersion", "projectId", "createdAt", "snapshotRefs",
                "schemaVersions", "excludedRefs", "scopeDigest"):
        if key not in manifest:
            return None, f"manifest lacks {key}"
    if (manifest["backupId"] != backup_dir.name or not isinstance(manifest["projectId"], str)
            or not manifest["projectId"] or type(manifest["formatVersion"]) is not int):
        return None, "invalid backup identity or format"
    refs, versions = manifest["snapshotRefs"], manifest["schemaVersions"]
    if (not isinstance(refs, list) or not refs or any(
            not isinstance(r, dict) or r.get("kind") not in ("snapshot", "git-commit")
            or not isinstance(r.get("ref"), str) or not r["ref"] or type(r.get("dirty")) is not bool
            for r in refs)):
        return None, "invalid snapshot references"
    if (not isinstance(versions, dict) or not versions or any(
            not isinstance(v, str) or not v for v in versions.values())):
        return None, "invalid schema versions"
    if not manifest["files"] or not isinstance(manifest["excludedRefs"], list):
        return None, "invalid backup scope"
    if not isinstance(manifest["scopeDigest"], str) or not re.fullmatch(r"[a-f0-9]{64}", manifest["scopeDigest"]):
        return None, "invalid scope digest"
    return manifest, None


def _freshness(runs, restored_digests):
    """Re-judge old runs from input digests; never yields PASS."""
    result = []
    for run in runs or []:
        inputs = run.get("inputDigests") if isinstance(run, dict) else None
        if not inputs:
            state = "unknown"
        elif all(restored_digests.get(ref) == digest for ref, digest in inputs.items()):
            state = "digest-match"
        else:
            state = "stale"
        result.append({"runId": run.get("runId") if isinstance(run, dict) else None,
                       "freshness": state, "autoPass": False})
    return result


def restore(backup_dir, target_root, *, approve_overwrite=False, pre_backup=None,
            supported_formats=None, supported_schemas=None, migrate=None,
            reindex=None, compare=None, runs=None, free_bytes=None,
            journal_path=None, expected_project_id=None, inspect=None,
            expect_snapshot=None, expect_profile=None, validate_schema=None):
    """Return a RestoreReport dict. The target is changed only on activation."""
    started = time.monotonic()
    backup_dir = Path(backup_dir)
    target = Path(target_root)
    journal = RecoveryJournal(journal_path or target.parent / f".{target.name}.recovery-journal.jsonl")
    report = {"backupRef": {"path": str(backup_dir), "backupId": None},
              "targetRoot": str(target), "preflightStatus": "unknown",
              "missingFiles": [], "invalidFiles": [], "versionIssues": [],
              "validationResult": {"paths": "unknown", "hash": "unknown",
                                   "schema": "unknown", "ids": "unknown",
                                   "references": "unknown", "migration": "not-needed",
                                   "reindex": "unknown", "comparison": "unknown"},
              "activationState": "not-activated", "diagnostics": [],
              "runFreshness": [], "preBackupRef": None, "retainedPrevious": None,
              "measurements": {"restoreSeconds": None, "backupAgeSeconds": None,
                               "rpoTarget": None, "rtoTarget": None},
              "recoveryJournal": {"path": str(journal.path), "entries": journal.entries}}
    staging = None

    def finish(preflight=None, activation=None):
        if preflight:
            report["preflightStatus"] = preflight
        if activation:
            report["activationState"] = activation
        report["measurements"]["restoreSeconds"] = round(time.monotonic() - started, 6)
        report["recoveryJournal"]["writeError"] = journal.write_error
        return report

    def abort(step, status, preflight=None, detail=None):
        journal.record(step, status, detail)
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        return finish(preflight, "not-activated")

    if (not target.name or target.is_symlink() or target.resolve() == backup_dir.resolve()
            or target.resolve() in backup_dir.resolve().parents
            or backup_dir.resolve() in target.resolve().parents):
        report["diagnostics"].append("target must be separate from the backup and cannot be a symlink")
        return finish("invalid", "not-activated")
    journal.record("restore", "started", {"backup": str(backup_dir)})
    if journal.write_error:
        report["diagnostics"].append("Recovery journal is not writable: " + journal.write_error)
        return finish("failed", "not-activated")
    manifest, error = _load_manifest(backup_dir)
    if manifest is None:
        report["diagnostics"].append(error)
        return abort("preflight", "manifest-invalid", "invalid", error)
    report["backupRef"]["backupId"] = manifest["backupId"]
    if "scopeDigest" in manifest:
        try:
            scope = [(f["relativePath"], f["kind"], f["sha256"]) for f in manifest["files"]]
            scope_ok = hashlib.sha256(json.dumps(scope).encode()).hexdigest() == manifest["scopeDigest"]
        except (KeyError, TypeError):
            scope_ok = False
        if not scope_ok:
            report["diagnostics"].append("manifest scope digest mismatch")
            return abort("preflight", "scope-mismatch", "invalid")
    if expected_project_id is not None and manifest["projectId"] != expected_project_id:
        report["diagnostics"].append("projectId differs from expected; mixed project refused")
        return abort("preflight", "project-mismatch", "invalid")
    if expect_snapshot is not None:
        refs = [r.get("ref") if isinstance(r, dict) else r for r in manifest.get("snapshotRefs", [])]
        if expect_snapshot not in refs or any(
                isinstance(r, dict) and r.get("kind") == "snapshot" and r.get("ref") != expect_snapshot
                for r in manifest.get("snapshotRefs", [])):
            report["diagnostics"].append("snapshot mismatch")
            return abort("preflight", "snapshot-mismatch", "invalid")
    if expect_profile is not None and manifest.get("profileId") != expect_profile:
        report["diagnostics"].append("profile mismatch or unknown")
        return abort("preflight", "profile-mismatch", "invalid")

    if supported_formats is None:
        report["versionIssues"].append({"kind": "format-unverified",
                                        "formatVersion": manifest["formatVersion"]})
    elif manifest["formatVersion"] not in supported_formats:
        report["versionIssues"].append({"kind": "format-unsupported",
                                        "formatVersion": manifest["formatVersion"]})
    schemas = manifest.get("schemaVersions") or {}
    if schemas and supported_schemas is None:
        report["versionIssues"].append({"kind": "schema-unverified"})
    if supported_schemas is not None and isinstance(schemas, dict):
        for name, version in schemas.items():
            if supported_schemas.get(name) != version:
                report["versionIssues"].append(
                    {"kind": "schema-differs", "schema": name, "backup": version,
                     "current": supported_schemas.get(name)})
    migratable = [v for v in report["versionIssues"] if v["kind"] == "schema-differs"]
    blocking_version = [v for v in report["versionIssues"] if v["kind"] != "schema-differs"]

    entries, total, seen = [], 0, set()
    for item in manifest["files"]:
        rel = _safe_relative(item.get("relativePath") if isinstance(item, dict) else None)
        if rel is None:
            report["invalidFiles"].append({"relativePath": str(item.get("relativePath"))
                                           if isinstance(item, dict) else str(item),
                                           "reason": "unsafe-path"})
            continue
        if rel.as_posix().casefold() in seen:
            report["invalidFiles"].append({"relativePath": rel.as_posix(), "reason": "duplicate-path"})
            continue
        seen.add(rel.as_posix().casefold())
        kind = item.get("kind")
        if (type(item.get("required")) is not bool or type(item.get("byteLength")) is not int
                or item["byteLength"] < 0 or not isinstance(item.get("sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"])
                or ("bundled" in item and type(item["bundled"]) is not bool)):
            report["invalidFiles"].append({"relativePath": rel.as_posix(), "reason": "malformed-entry"})
            continue
        if kind not in KINDS and kind != DERIVED_KIND:
            report["invalidFiles"].append({"relativePath": rel.as_posix(),
                                           "reason": f"unknown-kind:{kind}"})
            continue
        required = item.get("required", True) is not False and kind != DERIVED_KIND
        if item.get("bundled") is False:
            report["missingFiles"].append({"relativePath": rel.as_posix(), "kind": kind,
                                           "required": required, "reason": "reference-only"})
            continue
        try:
            src = _stored(backup_dir, rel)
        except (BackupError, OSError):
            report["invalidFiles"].append({"relativePath": rel.as_posix(), "reason": "unsafe-path"})
            continue
        if not src.is_file():
            report["missingFiles"].append({"relativePath": rel.as_posix(),
                                           "kind": kind, "required": required})
            continue
        size = src.stat().st_size
        if size != item.get("byteLength") or _sha256(src) != item.get("sha256"):
            report["invalidFiles"].append({"relativePath": rel.as_posix(), "kind": kind,
                                           "required": required, "reason": "hash-or-length"})
            continue
        entries.append((rel, item))
        total += size

    # A derived index that is damaged is rebuilt from the source of truth.
    bad_missing = [e for e in report["missingFiles"] if e["required"]]
    bad_invalid = [e for e in report["invalidFiles"] if e.get("kind") != DERIVED_KIND]
    derived_bad = [e for e in report["missingFiles"] + report["invalidFiles"]
                   if e.get("kind") == DERIVED_KIND]
    if derived_bad and not bad_missing and not bad_invalid:
        report["diagnostics"].append("derived index damaged; rebuild from restored sources")
    report["validationResult"]["paths"] = "fail" if any(
        e.get("reason") == "unsafe-path" for e in report["invalidFiles"]) else "pass"
    report["validationResult"]["hash"] = "fail" if (bad_missing or bad_invalid) else "pass"
    if bad_missing or bad_invalid or blocking_version or any(
            e.get("reason") == "unsafe-path" for e in report["invalidFiles"]):
        return abort("preflight", "validation-failed", "failed")
    if migratable and migrate is None:
        report["validationResult"]["migration"] = "unknown"
        report["diagnostics"].append("schema versions differ and no migration was supplied")
        return abort("preflight", "migration-missing", "failed")
    report["preflightStatus"] = "passed"

    created = manifest.get("createdAt")
    try:
        stamp = datetime.fromisoformat(created.replace("Z", "+00:00"))
        report["measurements"]["backupAgeSeconds"] = max(
            0.0, (datetime.now(timezone.utc) - stamp).total_seconds())
    except (AttributeError, TypeError, ValueError):
        report["diagnostics"].append("createdAt unreadable; RPO not measured")

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        available = free_bytes if free_bytes is not None else shutil.disk_usage(target.parent).free
    except OSError as exc:
        return abort("space", "permission" if isinstance(exc, PermissionError) else "io-error", detail=str(exc))
    if available < total:
        report["diagnostics"].append(f"need {total} bytes, {available} available")
        return abort("space", "insufficient-space", detail={"need": total, "free": available})

    existing = target.exists() and any(target.iterdir()) if target.is_dir() else target.exists()
    try:
        with contextlib.ExitStack() as stack:
            if existing and target.is_dir():
                stack.enter_context(publication_lock(target))
            return _run(report, journal, finish, abort, backup_dir, target, entries, total,
                        existing, approve_overwrite, pre_backup, migratable, migrate,
                        reindex, compare, runs, manifest, inspect, validate_schema)
    except WriteBusy as exc:
        return abort("lock", "busy", detail=str(exc))


def _run(report, journal, finish, abort, backup_dir, target, entries, total, existing,
         approve_overwrite, pre_backup, migratable, migrate, reindex, compare, runs,
         manifest, inspect, validate_schema):
    token = uuid.uuid4().hex[:8]
    if existing:
        if not approve_overwrite:
            report["diagnostics"].append("overwriting an existing project needs explicit approval")
            return abort("approval", "approval-required", detail=None)
        if pre_backup is None:
            report["diagnostics"].append("pre-restore backup callable missing; overwrite refused")
            return abort("pre-backup", "missing", detail=None)
        try:
            report["preBackupRef"] = pre_backup(target)
            journal.record("pre-backup", "done", {"ref": str(report["preBackupRef"])})
        except Exception as exc:
            return abort("pre-backup", "failed", detail=str(exc))
        if not report["preBackupRef"]:
            return abort("pre-backup", "no-ref")

    staging = target.parent / f".{target.name}.restore-{token}"

    def cleanup_abort(step, status, detail=None):
        shutil.rmtree(staging, ignore_errors=True)
        journal.record(step, status, detail)
        return finish(None, "not-activated")

    try:
        journal.record("extract", "started", {"staging": str(staging)})
        for rel, _item in entries:
            dest = staging / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(_stored(backup_dir, rel), dest)
        copied_bad = [rel.as_posix() for rel, item in entries
                      if _sha256(staging / rel) != item["sha256"]]
        if copied_bad:
            report["invalidFiles"].extend({"relativePath": r, "reason": "hash-after-copy"}
                                          for r in copied_bad)
            report["validationResult"]["hash"] = "fail"
            return cleanup_abort("extract", "hash-after-copy")
        journal.record("extract", "done")

        if migratable:
            try:
                outcome = migrate(staging, migratable)
                if outcome is False or (isinstance(outcome, dict) and outcome.get("ok") is False):
                    raise ValueError("migration refused")
                report["validationResult"]["migration"] = "pass"
            except Exception as exc:
                report["validationResult"]["migration"] = "fail"
                report["diagnostics"].append(f"migration failed: {exc}")
                return cleanup_abort("migrate", "failed", str(exc))
            journal.record("migrate", "done")
        def run_check(key, step):
            if step is None:
                report["validationResult"][key] = "unknown"
                return True
            try:
                outcome = step(staging)
            except Exception as exc:
                report["validationResult"][key] = "fail"
                report["diagnostics"].append(f"{key} failed: {exc}")
                raise BackupError(f"{key} failed: {exc}") from exc
            ok = outcome is True or (isinstance(outcome, dict) and outcome.get("ok") is True)
            report["validationResult"][key] = "pass" if ok else "fail"
            journal.record(key, "done" if ok else "failed")
            return ok

        try:
            if not run_check("schema", validate_schema):
                return cleanup_abort("schema", "rejected")
            if inspect is None:
                report["validationResult"].update(ids="unknown", references="unknown")
            else:
                outcome = inspect(staging)
                checks = (outcome if isinstance(outcome, dict) else
                          {"ids": outcome, "references": outcome})
                for key in ("ids", "references"):
                    value = checks.get(key, checks.get("ok"))
                    report["validationResult"][key] = ("pass" if value is True else
                                                       "unknown" if value is None else "fail")
                if any(report["validationResult"][key] == "fail" for key in ("ids", "references")):
                    return cleanup_abort("inspect", "rejected")
                journal.record("inspect", "done")
            for key, step in (("reindex", reindex), ("comparison", compare)):
                if not run_check(key, step):
                    return cleanup_abort(key, "rejected")
        except Exception as exc:
            report["diagnostics"].append(f"validation failed: {exc}")
            return cleanup_abort("validation", "failed", str(exc))

        unresolved = [k for k, v in report["validationResult"].items() if v == "unknown"]
        if unresolved:
            report["diagnostics"].append(f"unjudged checks: {unresolved}; not activated")
            report["activationState"] = "not-activated"
            report["preflightStatus"] = "passed"
            shutil.rmtree(staging, ignore_errors=True)
            journal.record("activate", "withheld-unknown", unresolved)
            return finish(None, "not-activated")

        # Migration and validation may have changed staged inputs. Judge old runs
        # against the actual restored generation rather than the backup hashes.
        digests = {rel.as_posix(): _sha256(staging / rel) for rel, _ in entries
                   if (staging / rel).is_file()}
        previous = None
        journal.record("activate", "started")
        if existing:
            previous = target.parent / f".{target.name}.previous-{token}"
            journal.record("activate", "previous-planned", {"target": str(target), "previous": str(previous),
                                                         "staging": str(staging)})
            if journal.write_error:
                report["diagnostics"].append("Recovery journal failed during activation")
                return cleanup_abort("activate", "journal-failed")
            os.replace(target, previous)
            journal.record("activate", "previous-retained", {"target": str(target), "previous": str(previous)})
            if journal.write_error:
                os.replace(previous, target)
                report["diagnostics"].append("Recovery journal failed during activation")
                return cleanup_abort("activate", "journal-failed")
        if journal.write_error:
            report["diagnostics"].append("Recovery journal failed during activation")
            return cleanup_abort("activate", "journal-failed")
        try:
            os.replace(staging, target)
        except BaseException:
            if previous is not None and not target.exists():
                os.replace(previous, target)
            raise
        report["retainedPrevious"] = str(previous) if previous else None
        report["runFreshness"] = _freshness(runs, digests)
        journal.record("activate", "done")
        return finish("passed", "activated")
    except KeyboardInterrupt:
        shutil.rmtree(staging, ignore_errors=True)
        journal.record("restore", "interrupted")
        raise
    except OSError as exc:
        status = "permission" if isinstance(exc, PermissionError) else "io-error"
        report["diagnostics"].append(f"{status}: {exc}")
        return cleanup_abort("restore", status, str(exc))


def recover_previous(target_root, previous_root, *, approved=False):
    """Recover a retained generation after an interrupted switch. Never overwrite a live root."""
    target, previous = Path(target_root).absolute(), Path(previous_root).absolute()
    if not approved:
        raise BackupError("Recovery requires explicit approval")
    pattern = re.escape("." + target.name + ".previous-") + r"[a-f0-9]{8}\Z"
    if (previous.parent != target.parent or not re.fullmatch(pattern, previous.name)
            or previous.is_symlink() or not previous.is_dir() or target.exists()):
        raise BackupError("Invalid previous generation or target already exists")
    with publication_lock(target):
        if target.exists():
            raise BackupError("Target already exists")
        os.replace(previous, target)
    return dict(state="recovered", targetRoot=str(target))


def store_migration(steps, target_version, approved_plan_digest, confirmed_by, *, expected_context=None):
    """Adapt the reviewed docs/94 generation-store migration to a staged restore."""
    import schema_migration
    if not approved_plan_digest or not confirmed_by:
        raise BackupError("Migration requires a confirmed plan")

    def migrate(staging, issues):
        plan = schema_migration.plan(staging, steps, target_version, expected_context=expected_context)
        if plan["planDigest"] != approved_plan_digest or plan["compatibility"] != "compatible":
            raise BackupError("Staged migration differs from the approved plan")
        journal = schema_migration.migrate(staging, approved_plan_digest, steps, target_version,
                                           confirmed_by=confirmed_by, expected_context=expected_context)
        if journal["state"] != "committed":
            raise BackupError("Migration did not commit")
        return True

    return migrate
