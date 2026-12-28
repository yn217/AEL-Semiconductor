"""Backup/restore, multi-DB schema migration with rollback, and a release verdict (REM-055).

Local reference implementation. It does not publish, send data externally, or
claim independent acceptance. Secrets/caches are excluded by default.
"""
import hashlib
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

FORMAT = 1
MANIFEST = "backup-manifest.json"
EXCLUDED_NAMES = {".env", "credentials.json", "provider-config.json", ".git", "__pycache__", ".cache",
                  ".sael-cache", "node_modules"}
KINDS = {".sv": "source", ".v": "source", ".md": "source", ".json": "sidecar", ".sql": "config"}


class BackupError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _excluded(rel):
    return any(p.lower() in EXCLUDED_NAMES or p.lower().startswith(".env.")
               or p.lower().endswith((".key", ".pem", ".pfx", ".p12")) for p in rel.parts)


def _scan(project):
    out = {}
    for p in sorted(Path(project).rglob("*")):
        rel = p.relative_to(project)
        if p.is_symlink():
            raise BackupError("symlink_in_project")
        if p.is_file() and not _excluded(rel):
            out[rel.as_posix()] = p
    return out


def create_backup(project, destination, project_id="project", free_bytes=None):
    """Stage, hash, verify, then rename. An interrupted backup has no manifest and is invalid."""
    project, destination = Path(project).resolve(), Path(destination).resolve()
    if destination.is_relative_to(project) or project.is_relative_to(destination):
        raise BackupError("overlapping_paths")
    if destination.exists():
        raise BackupError("destination_exists")
    files = _scan(project)
    need = sum(p.stat().st_size for p in files.values())
    if free_bytes is None:
        free_bytes = shutil.disk_usage(destination.parent).free
    if need > free_bytes:
        raise BackupError("insufficient_space")
    before = {n: sha256(p) for n, p in files.items()}
    stage = Path(tempfile.mkdtemp(prefix=destination.name + ".staging-", dir=destination.parent))
    try:
        for name, p in files.items():
            target = stage / "files" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
        entries = []
        for name in files:
            if sha256(stage / "files" / name) != before[name] or sha256(files[name]) != before[name]:
                raise BackupError("input_changed_during_backup")
            entries.append(dict(relativePath=name, kind=KINDS.get(Path(name).suffix, "source"),
                                byteLength=files[name].stat().st_size, sha256=before[name], required=True))
        scope = hashlib.sha256(json.dumps([(e["relativePath"], e["sha256"]) for e in entries]).encode()).hexdigest()
        manifest = dict(formatVersion=FORMAT, projectId=project_id, files=entries,
                        excludedRefs=sorted(EXCLUDED_NAMES), derivedIndexIncluded=False, scopeDigest=scope)
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf8")
        stage.rename(destination)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return manifest


def verify_backup(backup):
    backup = Path(backup).resolve()
    mp = backup / MANIFEST
    if not mp.is_file():
        raise BackupError("manifest_missing")
    try:
        manifest = json.loads(mp.read_text(encoding="utf8"))
    except ValueError:
        raise BackupError("manifest_invalid")
    if manifest.get("formatVersion") != FORMAT:
        raise BackupError("unsupported_format")
    listed = set()
    for e in manifest["files"]:
        rel = Path(e["relativePath"])
        if not rel.parts or rel.is_absolute() or ".." in rel.parts or e["relativePath"] in listed:
            raise BackupError("unsafe_path")
        p = backup / "files" / rel
        if any(part.is_symlink() for part in (p, *p.parents) if part != backup.parent):
            raise BackupError("unsafe_path")
        if not p.resolve().is_relative_to(backup / "files"):
            raise BackupError("unsafe_path")
        if not p.is_file():
            raise BackupError("file_missing:" + e["relativePath"])
        if p.stat().st_size != e["byteLength"] or sha256(p) != e["sha256"]:
            raise BackupError("hash_mismatch:" + e["relativePath"])
        listed.add(e["relativePath"])
    scope = hashlib.sha256(json.dumps([(e["relativePath"], e["sha256"]) for e in manifest["files"]]).encode()).hexdigest()
    if manifest.get("scopeDigest") != scope:
        raise BackupError("scope_digest_mismatch")
    actual = {p.relative_to(backup / "files").as_posix() for p in (backup / "files").rglob("*") if p.is_file()}
    if actual != listed:
        raise BackupError("unlisted_file")
    return manifest


def restore(backup, target, expected_project_id=None, overwrite_approved=False):
    """Restore into a sibling stage, verify, then switch. The old target is kept on failure."""
    target = Path(target).resolve()
    backup = Path(backup).resolve()
    if target.is_relative_to(backup) or backup.is_relative_to(target):
        raise BackupError("overlapping_paths")
    manifest = verify_backup(backup)
    if expected_project_id and manifest["projectId"] != expected_project_id:
        raise BackupError("project_mismatch")
    if target.exists() and not overwrite_approved:
        raise BackupError("overwrite_not_approved")
    old = target.with_name(target.name + ".prev")
    if old.exists():
        raise BackupError("previous_generation_exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=target.name + ".restore-", dir=target.parent))
    try:
        shutil.copytree(backup / "files", stage, dirs_exist_ok=True)
        for e in manifest["files"]:
            if sha256(stage / e["relativePath"]) != e["sha256"]:
                raise BackupError("hash_mismatch_after_copy")
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    if target.exists():
        target.rename(old)
    try:
        stage.rename(target)
    except BaseException:
        if old.exists():
            old.rename(target)
        raise
    return dict(preflightStatus="ok", activationState="activated", previousKept=old.exists(),
                validationResult="hash_verified", derivedIndex="rebuild_required")


def _check_database(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise BackupError("integrity_check_failed")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise BackupError("foreign_key_check_failed")


def _offline_paths(paths):
    paths = [Path(p).resolve() for p in paths]
    if len(set(paths)) != len(paths):
        raise BackupError("duplicate_database")
    for p in paths:
        if not p.is_file():
            raise BackupError("database_missing:" + p.name)
        if any(p.with_name(p.name + suffix).exists() for suffix in ("-wal", "-journal")):
            raise BackupError("database_not_quiescent:" + p.name)
    return paths


def _sqlite_copy(source, destination):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(destination)) as dst:
        src.backup(dst)
    _check_database(destination)


def migrate_databases(paths, steps, target_version, interrupt_after=None):
    """Migrate SQLite files via user_version steps ({from_version: sql}).

    All migrations run on copies after a backup of every DB. Any failure leaves all
    originals untouched; a failure while swapping rolls swapped DBs back from backups.
    """
    paths = _offline_paths(paths)
    if type(target_version) is not int or target_version < 0:
        raise BackupError("invalid_target_version")
    work, backups = {}, {}
    created = []
    completed = False
    try:
        for p in paths:
            backups[p] = p.with_name(p.name + ".bak")
            checksum = p.with_name(p.name + ".bak.sha256")
            if backups[p].exists() or checksum.exists():
                raise BackupError("backup_exists:" + p.name)
            backups[p].touch(exist_ok=False)
            created.append(backups[p])
            _sqlite_copy(p, backups[p])
            checksum.write_text(sha256(backups[p]), encoding="ascii")
            created.append(checksum)
            fd, name = tempfile.mkstemp(prefix=p.name + ".", suffix=".mig", dir=p.parent)
            os.close(fd)
            work[p] = Path(name)
            _sqlite_copy(backups[p], work[p])
            with closing(sqlite3.connect(work[p])) as db:
                v = db.execute("PRAGMA user_version").fetchone()[0]
                if v > target_version:
                    raise BackupError(f"newer_schema:{p.name}")
                while v < target_version:
                    if v not in steps:
                        raise BackupError(f"no_migration_path:{p.name}:{v}")
                    db.executescript("BEGIN;" + steps[v] + f";PRAGMA user_version={v + 1};COMMIT;")
                    v += 1
            _check_database(work[p])
        swapped = []
        try:
            _offline_paths(paths)
            for i, p in enumerate(paths):
                if interrupt_after == i:
                    raise BackupError("interrupted")
                os.replace(work[p], p)
                swapped.append(p)
        except BaseException:
            # Keep every backup if restoring a swapped database itself fails.
            completed = bool(swapped)
            for p in swapped:
                shutil.copy2(backups[p], p)
            completed = False
            raise
        completed = True
    finally:
        for p in work.values():
            p.unlink(missing_ok=True)
        if not completed:
            for p in created:
                p.unlink(missing_ok=True)
    return {p.name: backups[p].name for p in paths}


def rollback_databases(paths):
    paths = _offline_paths(paths)
    backups = {}
    for p in paths:
        b = p.with_name(p.name + ".bak")
        checksum = p.with_name(p.name + ".bak.sha256")
        if not b.is_file() or not checksum.is_file():
            raise BackupError("backup_missing:" + p.name)
        if sha256(b) != checksum.read_text(encoding="ascii").strip():
            raise BackupError("backup_digest_mismatch:" + p.name)
        _check_database(b)
        backups[p] = b
    # Prepare both generations before changing any database. Each replacement
    # is atomic on its own filesystem; retain recovery copies if reversal fails.
    staged, current, swapped = {}, {}, []
    keep_recovery = False
    try:
        for p, b in backups.items():
            for mapping, source, suffix in ((staged, b, ".rollback"), (current, p, ".recovery")):
                fd, name = tempfile.mkstemp(prefix=p.name + ".", suffix=suffix, dir=p.parent)
                os.close(fd)
                mapping[p] = Path(name)
                _sqlite_copy(source, mapping[p])
        _offline_paths(paths)
        try:
            for p in paths:
                os.replace(staged[p], p)
                swapped.append(p)
        except BaseException:
            errors = []
            for p in reversed(swapped):
                try:
                    os.replace(current[p], p)
                except OSError:
                    errors.append(str(current[p]))
            if errors:
                keep_recovery = True
                raise BackupError("recovery_required:" + ",".join(errors))
            raise
    finally:
        for p in staged.values():
            p.unlink(missing_ok=True)
        if not keep_recovery:
            for p in current.values():
                p.unlink(missing_ok=True)


def release_decision(checks, required_checks=()):
    """checks: {name: True|False|None}. Missing/None is not-evaluated, never pass."""
    failed = sorted(k for k, v in checks.items() if v is False)
    unknown = sorted(set(required_checks) - set(checks) |
                     {k for k, v in checks.items() if v is not True and v is not False})
    verdict = "blocked" if failed else "not_evaluated" if unknown or not checks else "ready"
    return dict(verdict=verdict, failed=failed, notEvaluated=unknown)


def inspect_migration_release(paths, target_version, required_checks=(), external_checks=None):
    """Collect read-only evidence for a specific offline database set.

    External checks remain the caller's responsibility. A ready verdict covers
    only the supplied required checks and the database checks listed here.
    """
    if type(target_version) is not int or target_version < 0:
        raise BackupError("invalid_target_version")
    paths = _offline_paths(paths)
    checks, databases = {}, []
    for p in paths:
        entry = {"database": str(p), "schemaVersion": None, "backupVersion": None, "issues": []}
        for label, candidate in (("current", p), ("backup", p.with_name(p.name + ".bak"))):
            try:
                if label == "backup":
                    checksum = p.with_name(p.name + ".bak.sha256")
                    if not candidate.is_file() or not checksum.is_file():
                        raise BackupError("backup_missing")
                    if sha256(candidate) != checksum.read_text(encoding="ascii").strip():
                        raise BackupError("backup_digest_mismatch")
                _check_database(candidate)
                with closing(sqlite3.connect(candidate.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                entry["schemaVersion" if label == "current" else "backupVersion"] = version
                if label == "current" and version != target_version:
                    raise BackupError("target_version_mismatch")
                if label == "backup" and version > target_version:
                    raise BackupError("backup_newer_than_target")
            except (BackupError, OSError, sqlite3.Error, UnicodeError) as exc:
                entry["issues"].append({"generation": label, "reason": str(exc)})
        databases.append(entry)
    checks["databaseSet"] = all(not d["issues"] for d in databases) if databases else None
    for name, value in (external_checks or {}).items():
        if name == "databaseSet":
            raise BackupError("reserved_check:databaseSet")
        checks[name] = value
    required = {"databaseSet", *required_checks}
    return {"targetVersion": target_version, "databases": databases, "checks": checks,
            "requiredChecks": sorted(required), **release_decision(checks, required)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inspect offline migration release evidence")
    parser.add_argument("--target-version", type=int, required=True)
    parser.add_argument("--required-check", action="append", default=[])
    parser.add_argument("--checks", type=Path, help="JSON object of external boolean or null checks")
    parser.add_argument("databases", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        external = {}
        if args.checks:
            if args.checks.stat().st_size > 1024 * 1024:
                raise BackupError("checks_too_large")
            external = json.loads(args.checks.read_text(encoding="utf-8"))
            if not isinstance(external, dict) or any(v is not None and type(v) is not bool for v in external.values()):
                raise BackupError("invalid_checks")
        report = inspect_migration_release(args.databases, args.target_version, args.required_check, external)
    except (BackupError, OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return {"ready": 0, "blocked": 1, "not_evaluated": 3}[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
