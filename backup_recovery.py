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
from pathlib import Path, PurePosixPath
import re
import time
import shutil
import uuid

from project_write_lock import WriteBusy, publication_lock
from source_index import Changed

KINDS = ("source", "sidecar", "review", "evidence", "config")
SECRET_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.pfx", "*credential*", "*secret*", "*token*", "id_rsa*")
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
    name = PurePosixPath(relative).name.lower()
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_PATTERNS)


def _resolve(root, relative):
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise BackupError("Invalid relative path: %r" % (relative,))
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or ":" in pure.parts[0]:
        raise BackupError("Path escapes project root: " + relative)
    path = root / pure
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise BackupError("Path escapes project root: " + relative)
    return path


def _is_remote(path):
    text = str(path)
    return text.startswith("\\\\") or text.startswith("//")


def plan_backup(project, entries, destination, include_dirty=None, include_secrets=False):
    """Present scope and capacity. Nothing is written. Unknown facts stay None/'unknown'."""
    root = Path(project)
    destination = Path(destination)
    files, excluded, problems = [], [], []
    for entry in entries:
        relative, kind = entry.get("path"), entry.get("kind")
        required, dirty = bool(entry.get("required", True)), bool(entry.get("dirty", False))
        if kind not in KINDS:
            problems.append("Unknown kind for %s: %r" % (relative, kind))
            continue
        try:
            path = _resolve(root, relative)
        except BackupError as exc:
            problems.append(str(exc))
            continue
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
    total = sum(item["byteLength"] for item in files)
    try:
        probe = destination
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        free = shutil.disk_usage(probe).free
    except OSError:
        free = None
    return dict(files=files, excludedRefs=excluded, totalBytes=total, freeBytes=free,
                capacity="unknown" if free is None else ("sufficient" if free >= total else "insufficient"),
                destinationConfidentiality="remote-unconfirmed" if _is_remote(destination) else "unknown",
                problems=problems, ok=not problems)


def create_backup(project, entries, destination, destination_approved=False, include_dirty=None,
                  include_secrets=False, project_id="unknown", snapshot_refs=(), schema_versions=None):
    """Create a backup, or raise leaving no valid backup. Returns the manifest."""
    root = Path(project)
    destination = Path(destination)
    plan = plan_backup(root, entries, destination, include_dirty, include_secrets)
    if not plan["ok"]:
        raise BackupError("; ".join(plan["problems"]))
    if not destination_approved:
        raise BackupError("Destination confidentiality is unconfirmed (docs/97); approval is required")
    if _is_remote(destination):
        raise BackupError("Remote destination is not sent to without explicit external-transfer consent")
    if plan["capacity"] != "sufficient":
        raise BackupError("Destination capacity is %s (need %d bytes)" % (plan["capacity"], plan["totalBytes"]))
    backup_id = "BKP-" + uuid.uuid4().hex
    staging = destination / (".staging-" + backup_id)
    final = destination / backup_id
    try:
        with publication_lock(root):
            before = {f["relativePath"]: _sha256(_resolve(root, f["relativePath"])) for f in plan["files"]}
            staging.mkdir(parents=True)
            files = []
            for item in plan["files"]:
                relative = item["relativePath"]
                target = staging / "files" / PurePosixPath(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(_resolve(root, relative), target)
                files.append(dict(item, sha256=before[relative]))
            manifest = dict(
                backupId=backup_id, formatVersion=FORMAT_VERSION, projectId=project_id,
                createdAt=datetime.now(timezone.utc).isoformat(),
                snapshotRefs=list(snapshot_refs), schemaVersions=dict(schema_versions or {}),
                files=files, excludedRefs=plan["excludedRefs"],
                scopeDigest=hashlib.sha256(json.dumps(
                    [(f["relativePath"], f["kind"], f["sha256"]) for f in files]).encode()).hexdigest())
            for item in files:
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
            os.replace(staging, final)
            return manifest
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_backup(backup_dir):
    """Return (valid, issues). Missing manifest (interrupted backup) is never valid."""
    backup_dir = Path(backup_dir)
    if not BACKUP_ID.fullmatch(backup_dir.name):
        return False, ["Not a finalized backup directory"]
    try:
        manifest = json.loads((backup_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, ["Manifest is missing or unreadable"]
    if not isinstance(manifest, dict) or manifest.get("formatVersion") != FORMAT_VERSION \
            or manifest.get("backupId") != backup_dir.name or not isinstance(manifest.get("files"), list):
        return False, ["Manifest version or identity is unsupported"]
    issues = []
    for item in manifest["files"]:
        try:
            path = backup_dir / "files" / PurePosixPath(item["relativePath"])
            if not path.is_file():
                issues.append("missing: " + item["relativePath"])
            elif path.stat().st_size != item["byteLength"] or _sha256(path) != item["sha256"]:
                issues.append("hash mismatch: " + item["relativePath"])
        except (KeyError, TypeError):
            issues.append("malformed file entry")
    return not issues, issues


def _stored(backup_dir, rel):
    nested = backup_dir / "files" / rel
    return nested if nested.is_file() else backup_dir / rel


def _safe_relative(text):
    if not isinstance(text, str) or not text:
        return None
    path = Path(text.replace("\\", "/"))
    if path.is_absolute() or path.drive or ".." in path.parts or text.startswith("/"):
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
    try:
        manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"manifest unreadable: {exc}"
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        return None, "manifest lacks files[]"
    for key in ("backupId", "formatVersion", "projectId"):
        if key not in manifest:
            return None, f"manifest lacks {key}"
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
            journal_path=None, expected_project_id=None, inspect=None):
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

    journal.record("restore", "started", {"backup": str(backup_dir)})
    manifest, error = _load_manifest(backup_dir)
    if manifest is None:
        report["diagnostics"].append(error)
        return abort("preflight", "manifest-invalid", "invalid", error)
    report["backupRef"]["backupId"] = manifest["backupId"]
    if expected_project_id is not None and manifest["projectId"] != expected_project_id:
        report["diagnostics"].append("projectId differs from expected; mixed project refused")
        return abort("preflight", "project-mismatch", "invalid")

    if supported_formats is None:
        report["versionIssues"].append({"kind": "format-unverified",
                                        "formatVersion": manifest["formatVersion"]})
    elif manifest["formatVersion"] not in supported_formats:
        report["versionIssues"].append({"kind": "format-unsupported",
                                        "formatVersion": manifest["formatVersion"]})
    schemas = manifest.get("schemaVersions") or {}
    if supported_schemas is not None and isinstance(schemas, dict):
        for name, version in schemas.items():
            if supported_schemas.get(name) != version:
                report["versionIssues"].append(
                    {"kind": "schema-differs", "schema": name, "backup": version,
                     "current": supported_schemas.get(name)})
    migratable = [v for v in report["versionIssues"] if v["kind"] == "schema-differs"]
    blocking_version = [v for v in report["versionIssues"] if v["kind"] != "schema-differs"]

    entries, total = [], 0
    for item in manifest["files"]:
        rel = _safe_relative(item.get("relativePath") if isinstance(item, dict) else None)
        if rel is None:
            report["invalidFiles"].append({"relativePath": str(item.get("relativePath"))
                                           if isinstance(item, dict) else str(item),
                                           "reason": "unsafe-path"})
            continue
        kind = item.get("kind")
        if kind not in KINDS and kind != DERIVED_KIND:
            report["invalidFiles"].append({"relativePath": rel.as_posix(),
                                           "reason": f"unknown-kind:{kind}"})
            continue
        required = item.get("required", True) is not False and kind != DERIVED_KIND
        src = _stored(backup_dir, rel)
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
    bad_invalid = [e for e in report["invalidFiles"]
                   if e.get("kind") != DERIVED_KIND and e.get("required", True)]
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
    except (AttributeError, ValueError):
        report["diagnostics"].append("createdAt unreadable; RPO not measured")

    target.parent.mkdir(parents=True, exist_ok=True)
    available = free_bytes if free_bytes is not None else shutil.disk_usage(target.parent).free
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
                        reindex, compare, runs, manifest, inspect)
    except WriteBusy as exc:
        return abort("lock", "busy", detail=str(exc))


def _run(report, journal, finish, abort, backup_dir, target, entries, total, existing,
         approve_overwrite, pre_backup, migratable, migrate, reindex, compare, runs,
         manifest, inspect):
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
                migrate(staging, migratable)
                report["validationResult"]["migration"] = "pass"
            except Exception as exc:
                report["validationResult"]["migration"] = "fail"
                report["diagnostics"].append(f"migration failed: {exc}")
                return cleanup_abort("migrate", "failed", str(exc))
            journal.record("migrate", "done")
        report["validationResult"]["schema"] = "pass" if not migratable else "pass-after-migration"
        for key, step in (("ids", inspect), ("references", inspect),
                          ("reindex", reindex), ("comparison", compare)):
            if step is None:
                report["validationResult"][key] = "unknown"
                continue
            try:
                outcome = step(staging)
            except Exception as exc:
                report["validationResult"][key] = "fail"
                report["diagnostics"].append(f"{key} failed: {exc}")
                return cleanup_abort(key, "failed", str(exc))
            ok = outcome is True or (isinstance(outcome, dict) and outcome.get("ok") is True)
            report["validationResult"][key] = "pass" if ok else "fail"
            journal.record(key, "done" if ok else "failed")
            if not ok:
                return cleanup_abort(key, "rejected")

        unresolved = [k for k, v in report["validationResult"].items() if v == "unknown"]
        if unresolved:
            report["diagnostics"].append(f"unjudged checks: {unresolved}; not activated")
            report["activationState"] = "not-activated"
            report["preflightStatus"] = "passed"
            shutil.rmtree(staging, ignore_errors=True)
            journal.record("activate", "withheld-unknown", unresolved)
            return finish(None, "not-activated")

        previous = None
        journal.record("activate", "started")
        if existing:
            previous = target.parent / f".{target.name}.previous-{token}"
            os.replace(target, previous)
        try:
            os.replace(staging, target)
        except OSError:
            if previous is not None:
                os.replace(previous, target)
            raise
        report["retainedPrevious"] = str(previous) if previous else None
        digests = {rel.as_posix(): item["sha256"] for rel, item in entries}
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
