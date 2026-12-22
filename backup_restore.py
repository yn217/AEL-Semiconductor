"""Multi-DB backup/restore rehearsal (REM-055, docs/98 + v0.97 contract). Synthetic/isolated use only.

Sources are opened read-only and never modified. Restore builds in a separate staging
area, verifies, and only then swaps; any failure leaves the previous target intact.
Does not claim cross-file atomicity or power-loss durability.
"""
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DDL = {
    "work": (ROOT / "db/combination-work-scope-candidate.sql",),
    "registry": (ROOT / "db/m2-request-registry-candidate.sql",),
    "index": (ROOT / "db/index-v1.sql",),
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
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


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
    for f in manifest["files"]:
        rel = f["relativePath"]
        if Path(rel).name != rel or rel in ("", ".", ".."):
            raise BackupRejected("path_escape")
        p = path / rel
        if not p.is_file():
            raise BackupRejected(f"missing_file:{rel}")
        if p.stat().st_size != f["byteLength"] or _sha(p) != f["sha256"]:
            raise BackupRejected(f"hash_mismatch:{rel}")
        if f["kind"] in DDL:
            scopes[f["kind"]] = _inspect(f["kind"], p)
    for role in DDL:
        if REQUIRED[role] and role not in scopes:
            raise BackupRejected(f"missing_file:{role}.db")
    if _check_set(scopes) != manifest["projectIds"]:
        raise BackupRejected("scope_mismatch")
    return manifest


def restore(backup, target, approve_overwrite=False, _fail_at=None):
    """Restore `backup` into directory `target` via a separate staging area.
    Existing target needs approval and must not be newer than the backup (no request-id loss)."""
    backup, target = Path(backup), Path(target)
    manifest = verify_backup(backup)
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
    if staging.exists() or prev.exists():
        raise BackupRejected("recovery_required")
    journal = target.with_name(target.name + ".recovery-journal.json")
    journal.write_text(json.dumps({"state": "staging", "backup": str(backup)}), encoding="utf-8")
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
        raise
    journal.unlink()
    report["activationState"] = "activated"
    return report
