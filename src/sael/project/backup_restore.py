"""Project backup and restore with manifest verification (docs/98 §8).

Also provides the multi-DB backup/restore rehearsal (create_backup/verify_backup/restore_databases).
`restore` dispatches on backup format: a backup with manifest.json is multi-DB, otherwise file-tree.
"""

from sael.project.resources import RESOURCE_ROOT
import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone

MANIFEST = "backup-manifest.json"
FORMAT_VERSION = 1
EXCLUDED_PARTS = {".git", ".sael-cache", "__pycache__", "node_modules"}
SECRET_NAMES = {".env", "provider-config.json", "credentials.json"}
SECRET_SUFFIXES = (".pem", ".key", ".pfx")


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            value.update(chunk)
    return value.hexdigest()


def classify(relative):
    """Return the file kind, or None when excluded by default."""
    if EXCLUDED_PARTS & set(relative.parts):
        return None
    if relative.name.lower() in SECRET_NAMES or relative.suffix.lower() in SECRET_SUFFIXES:
        return None
    if relative.parts[0] == ".sael":
        return "review" if "reviews" in relative.parts else "sidecar"
    if relative.parts[0] == "evidence":
        return "evidence"
    if relative.suffix.lower() in {".json", ".yaml", ".yml", ".toml"} and len(relative.parts) == 1:
        return "config"
    return "source"


def _safe_relative(name):
    if (not isinstance(name, str) or not name or "\\" in name or ":" in name
            or any(not part or part in (".", "..") or part != part.rstrip(" .")
                   or PureWindowsPath(part).is_reserved() for part in name.split("/"))):
        raise ValueError(f"Invalid backup path: {name}")
    relative = Path(name)
    if not name or relative.is_absolute() or relative.anchor or ".." in relative.parts:
        raise ValueError(f"Invalid backup path: {name}")
    return relative


def create(project, output, project_id="project"):
    project, output = project.resolve(), output.resolve()
    if not project.is_dir():
        raise ValueError("Project directory not found")
    if output.exists():
        raise ValueError("Backup directory already exists")
    if output.is_relative_to(project) or project.is_relative_to(output):
        raise ValueError("Backup must be outside the project")
    entries, excluded = [], []
    for path in sorted(project.rglob("*")):
        relative = path.relative_to(project)
        if path.is_symlink():
            raise ValueError(f"Symlink is not permitted: {relative.as_posix()}")
        if not path.is_file():
            continue
        kind = classify(relative)
        if kind is None:
            excluded.append(relative.as_posix())
            continue
        entries.append((path, relative, kind))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".backup-staging-") as temp:
        stage = Path(temp) / "backup"
        files = []
        for path, relative, kind in entries:
            before = digest(path)
            target = stage / "files" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if digest(path) != before or digest(target) != before:
                raise ValueError(f"Input changed during backup: {relative.as_posix()}")
            files.append(dict(relativePath=relative.as_posix(), kind=kind,
                              byteLength=target.stat().st_size, sha256=before, required=True))
        scope = hashlib.sha256(json.dumps([[f["relativePath"], f["sha256"]] for f in files]).encode()).hexdigest()
        manifest = dict(backupId=scope[:16], formatVersion=FORMAT_VERSION, projectId=project_id,
                        createdAt=datetime.now(timezone.utc).isoformat(), files=files,
                        excludedRefs=excluded, scopeDigest=scope)
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
        verify(stage)
        stage.rename(output)
    return manifest


def verify(backup):
    """Return the manifest, or raise when the backup is incomplete or altered."""
    backup = backup.resolve()
    manifest_path = backup / MANIFEST
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Backup manifest is missing (incomplete backup)")
    manifest = json.loads(manifest_path.read_text(encoding="utf8"))
    if manifest.get("formatVersion") != FORMAT_VERSION:
        raise ValueError("Unsupported backup format version")
    listed, folded = set(), set()
    scope = []
    for item in manifest["files"]:
        relative = _safe_relative(item["relativePath"])
        path = backup / "files" / relative
        key = relative.as_posix().casefold()
        if key in folded:
            raise ValueError("Duplicate backup path: " + item["relativePath"])
        folded.add(key)
        if (any(p.is_symlink() for p in (backup / "files", *path.parents)
                if p != backup and p.is_relative_to(backup))
                or path.is_symlink() or not path.is_file()):
            raise ValueError(f"Backup file missing: {item['relativePath']}")
        if path.stat().st_size != item["byteLength"] or digest(path) != item["sha256"]:
            raise ValueError(f"Backup file corrupted: {item['relativePath']}")
        listed.add(relative)
        scope.append([item["relativePath"], item["sha256"]])
    if hashlib.sha256(json.dumps(scope).encode()).hexdigest() != manifest.get("scopeDigest"):
        raise ValueError("Backup scope digest mismatch")
    for path in (backup / "files").rglob("*"):
        if path.is_symlink() or (path.is_file() and path.relative_to(backup / "files") not in listed):
            raise ValueError(f"Unexpected backup file: {path.relative_to(backup / 'files').as_posix()}")
    return manifest


def restore_tree(backup, target, replace=False):
    """Restore into a staging area, verify, then activate; keep the old project on failure."""
    target_is_link = target.is_symlink()
    backup, target = backup.resolve(), target.resolve()
    report = dict(backupRef=str(backup), targetRoot=str(target), preflightStatus="failed",
                  activationState="not-activated", missingFiles=[], invalidFiles=[])
    if target_is_link:
        report["invalidFiles"].append("Target must not be a symlink")
        return report
    if backup == target or backup in target.parents or target in backup.parents:
        report["invalidFiles"].append("Backup and target paths overlap")
        return report
    try:
        manifest = verify(backup)
    except ValueError as exc:
        report["invalidFiles"].append(str(exc))
        return report
    report["preflightStatus"] = "passed"
    if target.exists() and not replace:
        report["invalidFiles"].append("Target exists; explicit replace approval required")
        report["preflightStatus"] = "failed"
        return report
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=target.parent, prefix=".restore-staging-"))
    old = None
    try:
        shutil.copytree(backup / "files", stage, dirs_exist_ok=True)
        for item in manifest["files"]:
            if digest(stage / item["relativePath"]) != item["sha256"]:
                raise ValueError(f"Restored file mismatch: {item['relativePath']}")
        if target.exists():
            old = target.with_name(target.name + ".previous")
            if old.exists():
                raise ValueError("Previous generation already exists: " + old.name)
            os.replace(target, old)
        os.replace(stage, target)
        report["activationState"] = "activated"
    except (OSError, ValueError) as exc:
        report["invalidFiles"].append(str(exc))
        shutil.rmtree(stage, ignore_errors=True)
        if old is not None and not target.exists():
            os.replace(old, target)
    return report



# --- Multi-DB backup/restore rehearsal (REM-055, docs/98 + v0.97 contract). Synthetic/isolated use only.
# Sources are opened read-only and never modified. Restore builds in a separate staging
# area, verifies, and only then swaps; any failure leaves the previous target intact.
# Does not claim cross-file atomicity or power-loss durability.

ROOT = RESOURCE_ROOT
DDL = {
    "work": (ROOT / "contracts/db/combination-work-scope-candidate.sql",),
    "registry": (ROOT / "contracts/db/m2-request-registry-candidate.sql",),
    "index": (ROOT / "contracts/db/index-v1.sql",),
}
REQUIRED = {"work": True, "registry": True, "index": False}
FORMAT = "sael-backup-rehearsal-1"
SECRET_MARKERS = (".env", "secret", "credential", "provider-config", ".key", ".pem")
FINAL_STATES = ("committed", "rejected", "failed")


class BackupRejected(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _open(path, ro=False):
    db = sqlite3.connect(Path(path).resolve().as_uri() + ("?mode=ro" if ro else "?mode=rwc"), uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _signature(db):
    rows = db.execute("""SELECT type,name,tbl_name,sql FROM sqlite_schema
        WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name""").fetchall()
    return (db.execute("PRAGMA user_version").fetchone()[0], rows)


def _expected(role):
    with closing(sqlite3.connect(":memory:")) as db:
        for d in DDL[role]:
            db.executescript(d.read_text(encoding="utf-8"))
        return _signature(db)


def _check(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise BackupRejected("integrity")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise BackupRejected("foreign_key")


def _logical_digest(path):
    with closing(_open(path, True)) as db:
        h = hashlib.sha256()
        for line in db.iterdump():
            h.update(line.encode("utf-8") + b"\n")
        return h.hexdigest()


def _scope(role, db):
    q = {"work": ("SELECT project_id FROM exploration_run UNION SELECT project_id FROM work_request",
                  "SELECT snapshot_id FROM exploration_run"),
         "registry": ("SELECT project_id FROM request_reservation", None),
         "index": ("SELECT project_id FROM snapshot", "SELECT snapshot_id FROM snapshot")}[role]
    projects = sorted(r[0] for r in db.execute(q[0]))
    snaps = sorted(r[0] for r in db.execute(q[1])) if q[1] else []
    return projects, sorted(set(snaps))


def _request_ids(path):
    with closing(_open(path, True)) as db:
        return {tuple(r) for r in db.execute("SELECT project_id,request_id FROM request_reservation")}


def _inspect(role, path, quiesce=False):
    """Validate one DB (structure, integrity, scope) and return (projects, snapshots)."""
    with closing(_open(path, True)) as db:
        if _signature(db) != _expected(role):
            raise BackupRejected(f"unknown_variant:{role}")
        _check(db)
        if quiesce:
            if role == "work":
                if db.execute("SELECT 1 FROM exploration_run WHERE state IN ('queued','running','pausing','canceling')").fetchone():
                    raise BackupRejected("active_run")
                if db.execute("SELECT 1 FROM exploration_item WHERE status='running' OR lease_token IS NOT NULL").fetchone():
                    raise BackupRejected("active_lease")
                if db.execute("SELECT 1 FROM exploration_attempt WHERE ended_at IS NULL").fetchone():
                    raise BackupRejected("open_attempt")
            if role == "registry":
                marks = ",".join("?" * len(FINAL_STATES))
                if db.execute(f"SELECT 1 FROM request_reservation WHERE state NOT IN ({marks})", FINAL_STATES).fetchone():
                    raise BackupRejected("unresolved_intent")
        return _scope(role, db)


def _check_set(scopes):
    projects = {p for pr, _ in scopes.values() for p in pr}
    if len(projects) > 1:
        raise BackupRejected("mixed_project")
    if "index" in scopes:
        known = set(scopes["index"][1])
        if not set(scopes.get("work", ([], []))[1]) <= known:
            raise BackupRejected("mixed_snapshot")
    return sorted(projects)


def _rmtree(path):
    shutil.rmtree(path, ignore_errors=True)


def create_backup(sources, dest, extras=(), _fail_after=None):
    """sources: {role: path}. extras: [(kind, path)] flat files (secret-named ones are excluded).
    Writes `dest` only after every file is verified; manifest is written last."""
    dest = Path(dest)
    if dest.exists():
        raise BackupRejected("destination_exists")
    for role in DDL:
        if REQUIRED[role] and role not in sources:
            raise BackupRejected(f"missing_source:{role}")
    if set(sources) - set(DDL):
        raise BackupRejected("unknown_role")
    scopes = {r: _inspect(r, p, quiesce=True) for r, p in sources.items()}
    projects = _check_set(scopes)
    cut = {r: _logical_digest(p) for r, p in sources.items()}
    staging = dest.with_name(dest.name + ".staging")
    if staging.exists():
        raise BackupRejected("staging_exists")
    staging.mkdir(parents=True)
    try:
        files, excluded = [], []
        for i, (role, src) in enumerate(sorted(sources.items())):
            rel = f"{role}.db"
            with closing(_open(src, True)) as s, closing(_open(staging / rel)) as d:
                s.backup(d)
                _check(d)
            files.append({"relativePath": rel, "kind": role, "byteLength": (staging / rel).stat().st_size,
                          "sha256": _sha(staging / rel), "required": REQUIRED[role]})
            if _fail_after == role:
                raise BackupRejected("injected_stop")
        for kind, path in extras:
            path = Path(path)
            if any(m in path.name.lower() for m in SECRET_MARKERS):
                excluded.append({"name": path.name, "reason": "secret_default_excluded"})
                continue
            rel = f"{kind}-{path.name}"
            shutil.copyfile(path, staging / rel)
            files.append({"relativePath": rel, "kind": kind, "byteLength": (staging / rel).stat().st_size,
                          "sha256": _sha(staging / rel), "required": False})
        if {r: _logical_digest(p) for r, p in sources.items()} != cut:
            raise BackupRejected("source_changed")
        manifest = {"formatVersion": FORMAT, "projectIds": projects,
                    "snapshotRefs": sorted({s for _, sn in scopes.values() for s in sn}),
                    "files": files, "excludedRefs": excluded, "cutDigests": cut,
                    "scopeDigest": hashlib.sha256(json.dumps(sorted(f["sha256"] for f in files)).encode()).hexdigest()}
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
        staging.rename(dest)
    except BaseException:
        _rmtree(staging)
        raise
    return manifest


def verify_backup(path):
    """Return manifest after path/hash/schema/scope checks; raise BackupRejected otherwise."""
    path = Path(path)
    mf = path / "manifest.json"
    if not mf.is_file():
        raise BackupRejected("no_manifest")
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    if manifest.get("formatVersion") != FORMAT:
        raise BackupRejected("unsupported_format")
    scopes = {}
    paths = set()
    for f in manifest["files"]:
        rel = f["relativePath"]
        if Path(rel).name != rel or "\\" in rel or rel in ("", ".", ".."):
            raise BackupRejected("path_escape")
        if rel.casefold() in paths:
            raise BackupRejected("duplicate_file")
        paths.add(rel.casefold())
        p = path / rel
        if p.is_symlink() or not p.is_file():
            raise BackupRejected(f"missing_file:{rel}")
        if p.stat().st_size != f["byteLength"] or _sha(p) != f["sha256"]:
            raise BackupRejected(f"hash_mismatch:{rel}")
        if f["kind"] in DDL:
            if f["kind"] in scopes or rel != f"{f['kind']}.db":
                raise BackupRejected("duplicate_or_invalid_role")
            scopes[f["kind"]] = _inspect(f["kind"], p)
    for role in DDL:
        if REQUIRED[role] and role not in scopes:
            raise BackupRejected(f"missing_file:{role}.db")
    if _check_set(scopes) != manifest["projectIds"]:
        raise BackupRejected("scope_mismatch")
    if sorted({s for _, snapshots in scopes.values() for s in snapshots}) != manifest.get("snapshotRefs"):
        raise BackupRejected("snapshot_scope_mismatch")
    digest = hashlib.sha256(json.dumps(sorted(f["sha256"] for f in manifest["files"])).encode()).hexdigest()
    if digest != manifest.get("scopeDigest"):
        raise BackupRejected("scope_digest_mismatch")
    return manifest


def preview_database_restore(backup, target):
    """Inspect a multi-DB restore without creating files or activating a generation."""
    backup, target = Path(backup), Path(target)
    manifest = verify_backup(backup)
    blockers = []
    resolved_backup, resolved_target = backup.resolve(), target.resolve()
    if target.is_symlink():
        blockers.append("target_symlink")
    if (resolved_backup == resolved_target or resolved_backup in resolved_target.parents
            or resolved_target in resolved_backup.parents):
        blockers.append("overlapping_paths")
    exists = target.exists()
    if exists and not target.is_dir():
        blockers.append("target_not_directory")
    recovery_paths = [target.with_name(target.name + suffix)
                      for suffix in (".restore-staging", ".prev", ".recovery-journal.json")]
    if any(p.exists() or p.is_symlink() for p in recovery_paths):
        blockers.append("recovery_required")
    old_registry = target / "registry.db"
    if old_registry.is_file():
        try:
            if not _request_ids(old_registry) <= _request_ids(backup / "registry.db"):
                blockers.append("stale_backup")
        except sqlite3.Error:
            blockers.append("target_registry_unreadable")
    return {"backupRef": str(backup), "targetRoot": str(target),
            "preflightStatus": "blocked" if blockers else "ready",
            "blockers": blockers, "overwriteApprovalRequired": exists,
            "files": [{"relativePath": f["relativePath"], "kind": f["kind"],
                       "byteLength": f["byteLength"]} for f in manifest["files"]],
            "activationState": "not_activated"}


def restore_databases(backup, target, approve_overwrite=False, _fail_at=None):
    """Restore `backup` into directory `target` via a separate staging area.
    Existing target needs approval and must not be newer than the backup (no request-id loss)."""
    backup, target = Path(backup), Path(target)
    if target.is_symlink():
        raise BackupRejected("target_symlink")
    manifest = verify_backup(backup)
    if backup.resolve() == target.resolve() or backup.resolve() in target.resolve().parents or target.resolve() in backup.resolve().parents:
        raise BackupRejected("overlapping_paths")
    report = {"backupRef": str(backup), "targetRoot": str(target), "activationState": "not_activated"}
    exists = target.exists()
    if exists:
        if not approve_overwrite:
            raise BackupRejected("overwrite_not_approved")
        old_reg = target / "registry.db"
        if old_reg.is_file() and not _request_ids(old_reg) <= _request_ids(backup / "registry.db"):
            raise BackupRejected("stale_backup")
    staging = target.with_name(target.name + ".restore-staging")
    prev = target.with_name(target.name + ".prev")
    journal = target.with_name(target.name + ".recovery-journal.json")
    if any(p.exists() or p.is_symlink() for p in (staging, prev, journal)):
        raise BackupRejected("recovery_required")
    try:
        with journal.open("x", encoding="utf-8") as stream:
            json.dump({"state": "staging", "backup": str(backup)}, stream)
    except FileExistsError as exc:
        raise BackupRejected("recovery_required") from exc
    try:
        staging.mkdir(parents=True)
        for f in manifest["files"]:
            if _fail_at == "copy":
                raise OSError(28, "No space left on device")
            shutil.copyfile(backup / f["relativePath"], staging / f["relativePath"])
        copied = {"files": manifest["files"]}
        for f in copied["files"]:
            if _sha(staging / f["relativePath"]) != f["sha256"]:
                raise BackupRejected(f"hash_mismatch:{f['relativePath']}")
        for f in manifest["files"]:
            if f["kind"] in DDL:
                _inspect(f["kind"], staging / f["relativePath"])
        shutil.copyfile(backup / "manifest.json", staging / "manifest.json")
        if exists:
            target.rename(prev)
        try:
            if _fail_at == "swap":
                raise OSError("injected swap failure")
            staging.rename(target)
        except BaseException:
            if exists:
                prev.rename(target)
            raise
        if exists:
            _rmtree(prev)
    except BaseException:
        _rmtree(staging)
        journal.write_text(json.dumps({"state": "failed", "backup": str(backup)}), encoding="utf-8")
        # A handled failure may be retried only after rollback and cleanup are
        # confirmed. A process crash leaves the journal for explicit recovery.
        if not staging.exists() and not prev.exists() and target.exists() == exists:
            journal.unlink()
        raise
    journal.unlink()
    report["activationState"] = "activated"
    return report


def restore(backup, target, replace=False, approve_overwrite=False, _fail_at=None):
    if (Path(backup) / "manifest.json").is_file() or approve_overwrite or _fail_at:
        return restore_databases(backup, target, approve_overwrite or replace, _fail_at)
    return restore_tree(Path(backup), Path(target), replace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create")
    make.add_argument("project", type=Path)
    make.add_argument("output", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("backup", type=Path)
    preview = commands.add_parser("preview")
    preview.add_argument("backup", type=Path)
    preview.add_argument("target", type=Path)
    back = commands.add_parser("restore")
    back.add_argument("backup", type=Path)
    back.add_argument("target", type=Path)
    back.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "create":
            create(args.project, args.output)
        elif args.command == "verify":
            verify(args.backup)
        elif args.command == "preview":
            report = preview_database_restore(args.backup, args.target)
            print(json.dumps(report, indent=2))
            if report["preflightStatus"] != "ready":
                sys.exit(1)
        else:
            report = restore(args.backup, args.target, args.replace)
            print(json.dumps(report, indent=2))
            if report["activationState"] not in ("activated",):
                sys.exit(1)
    except (OSError, ValueError, KeyError, BackupRejected) as exc:
        parser.exit(1, f"{exc}\n")
    print("OK")


if __name__ == "__main__":
    main()
