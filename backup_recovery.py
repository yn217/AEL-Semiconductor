"""Backup creation per docs/98 8.2: plan, lock, stage, manifest, verify, commit."""
import datetime
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import uuid

from project_write_lock import publication_lock
from source_index import Changed

KINDS = ("source", "sidecar", "review", "evidence", "config")
SECRET_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.pfx", "*credential*", "*secret*", "*token*", "id_rsa*")
BACKUP_ID = re.compile(r"BKP-[a-f0-9]{32}\Z")
FORMAT_VERSION = 1
MANIFEST = "manifest.json"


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
                createdAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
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
