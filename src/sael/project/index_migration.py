"""Derived index migration onto a COPY (REM-020 / D05). Never activates a stage.

The source DB is opened read-only and is never modified. The result is an
unpublished stage file; cancel/failure removes only the stage this call made.
"""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path

ROOT = RESOURCE_ROOT
V1 = ROOT / "contracts/db/index-v1.sql"
OLD_M2 = ROOT / "contracts/db/combination-index-candidate.sql"
TYPED = ROOT / "contracts/db/combination-index-v2.sql"
COMB_KINDS = ("DecisionTable", "OperationDefinition", "InteractionCase", "ExplorationPlan",
              "GapRecord", "GapAction", "DomainDefinition", "ResourceDefinition",
              "ObservableDefinition", "CaseAssessment")


class MigrationRejected(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Cancelled(MigrationRejected):
    def __init__(self):
        super().__init__("cancelled")


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _open(path, ro=False):
    uri = Path(path).resolve().as_uri() + ("?mode=ro" if ro else "?mode=rwc")
    db = sqlite3.connect(uri, uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _signature(db):
    rows = db.execute("""SELECT type,name,tbl_name,sql FROM sqlite_schema
        WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name""").fetchall()
    return (db.execute("PRAGMA user_version").fetchone()[0], rows)


@lru_cache(maxsize=4)
def _expected(*ddl):
    with closing(sqlite3.connect(":memory:")) as db:
        for d in ddl:
            db.executescript(d.read_text(encoding="utf-8"))
        return _signature(db)


def classify(path):
    """Return 'v1', 'm2_old', 'm2_typed' or 'unknown'. user_version alone is never trusted."""
    with closing(_open(path, True)) as db:
        sig = _signature(db)
    for name, ddl in (("v1", (V1,)), ("m2_old", (V1, OLD_M2)), ("m2_typed", (V1, TYPED))):
        if sig == _expected(*ddl):
            return name
    return "unknown"


def _v1_tables():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(V1.read_text(encoding="utf-8"))
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' AND substr(name,1,11)<>'search_fts_' ORDER BY name")]
        return {n: [c[1] for c in db.execute(f"PRAGMA table_info({n})")] for n in names}


def _copy_v1(src, dst, cancel, interrupt):
    fingerprints = {}
    for table, cols in _v1_tables().items():
        names = ",".join(cols)
        order = ",".join(str(i + 1) for i in range(len(cols)))
        cursor = src.execute(f"SELECT {names} FROM {table} ORDER BY {order}")
        insert = f"INSERT INTO {table}({names}) VALUES({','.join('?' * len(cols))})"
        h = hashlib.sha256()
        while rows := cursor.fetchmany(1000):
            if cancel():
                raise Cancelled()
            dst.executemany(insert, rows)
            for row in rows:
                raw = repr(row).encode("utf8")
                h.update(len(raw).to_bytes(8, "big"))
                h.update(raw)
        fingerprints[table] = h.hexdigest()
        if interrupt == table:
            raise MigrationRejected("injected_stop")
    return fingerprints


def _fingerprints(db):
    result = {}
    for table, cols in _v1_tables().items():
        order = ",".join(str(i + 1) for i in range(len(cols)))
        h = hashlib.sha256()
        for row in db.execute(f"SELECT {','.join(cols)} FROM {table} ORDER BY {order}"):
            raw = repr(row).encode("utf8")
            h.update(len(raw).to_bytes(8, "big"))
            h.update(raw)
        result[table] = h.hexdigest()
    return result


def _check(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise MigrationRejected("integrity")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise MigrationRejected("foreign_key")


def _prev(live):
    return Path(str(live) + ".prev")


def _rolled_back(live):
    return Path(str(live) + ".rolledback")


def _receipt(path):
    return Path(str(path) + ".migration.json")


def _offline(path):
    for suffix in ("-wal", "-journal", "-shm"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            raise MigrationRejected("database_not_offline")


def _unused(path):
    """Reserve only a fresh database namespace, including SQLite sidecars."""
    for candidate in (path, _receipt(path), *(Path(str(path) + s) for s in ("-wal", "-journal", "-shm"))):
        if candidate.exists() or candidate.is_symlink():
            return False
    return True


def _regular_image(path):
    if path.is_symlink() or not path.is_file():
        raise MigrationRejected("unsafe_database_path")


def _read_receipt(path):
    try:
        if _receipt(path).is_symlink():
            raise ValueError()
        data = json.loads(_receipt(path).read_text(encoding="utf8"))
        if set(data) != {"sourceSha256", "stageSha256"}:
            raise ValueError()
        return data
    except (OSError, ValueError, TypeError):
        raise MigrationRejected("migration_receipt_required") from None


def activate(live, stage):
    """Switch `live` (v1/old M2) to a verified typed `stage`; the old file is kept as <live>.prev."""
    live, stage = Path(live), Path(stage)
    if not live.exists() or not stage.exists():
        raise MigrationRejected("missing_file")
    _regular_image(live)
    _regular_image(stage)
    if classify(stage) != "m2_typed":
        raise MigrationRejected("stage_not_typed")
    if classify(live) not in ("v1", "m2_old"):
        raise MigrationRejected("live_not_old")
    _offline(live)
    _offline(stage)
    with closing(_open(stage, True)) as db:
        _check(db)
    prev = _prev(live)
    if prev.exists():
        raise MigrationRejected("prev_exists")
    if not _unused(prev):
        raise MigrationRejected("prev_namespace_exists")
    if _receipt(live).exists():
        raise MigrationRejected("receipt_exists")
    receipt = _read_receipt(stage)
    if receipt != dict(sourceSha256=_sha(live), stageSha256=_sha(stage)):
        raise MigrationRejected("migration_basis_changed")
    import os
    from snapshot_index import _retain_image
    _retain_image(live, prev)
    try:
        os.replace(_receipt(stage), _receipt(live))
        try:
            os.replace(stage, live)
        except BaseException:
            os.replace(_receipt(live), _receipt(stage))
            raise
    except BaseException:
        prev.unlink(missing_ok=True)
        raise
    return live


def rollback(live):
    """Restore the old file kept by activate(); the typed file is kept as <live>.rolledback."""
    import os
    live = Path(live)
    prev, kept = _prev(live), _rolled_back(live)
    if not prev.exists():
        raise MigrationRejected("no_prev")
    if kept.exists():
        raise MigrationRejected("rolledback_exists")
    if not _unused(kept):
        raise MigrationRejected("rolledback_namespace_exists")
    if classify(prev) not in ("v1", "m2_old"):
        raise MigrationRejected("prev_not_old")
    if not live.exists() or classify(live) != "m2_typed":
        raise MigrationRejected("live_not_typed")
    _regular_image(live)
    _regular_image(prev)
    _offline(live)
    _offline(prev)
    receipt = _read_receipt(live)
    if receipt != dict(sourceSha256=_sha(prev), stageSha256=_sha(live)):
        raise MigrationRejected("migration_basis_changed")
    if _receipt(kept).exists():
        raise MigrationRejected("receipt_exists")
    from snapshot_index import _retain_image
    _retain_image(live, kept)
    try:
        os.replace(_receipt(live), _receipt(kept))
        try:
            os.replace(prev, live)
        except BaseException:
            os.replace(_receipt(kept), _receipt(live))
            raise
    except BaseException:
        kept.unlink(missing_ok=True)
        raise
    return live


def migrate_index(source, stage, cancel=None, _interrupt_after=None):
    """Build a typed-M2 stage from `source` (v1 or old M2 candidate). Returns stage path.

    Old M2 comb_* rows are rebuilt from v1 records. A source already typed,
    or of unknown layout, is rejected.
    """
    source, stage = Path(source), Path(stage)
    if not _unused(stage):
        raise MigrationRejected("destination_exists")
    if not source.is_file():
        raise MigrationRejected("missing_file")
    _offline(source)
    variant = classify(source)
    if variant == "m2_typed":
        raise MigrationRejected("already_typed")
    if variant not in ("v1", "m2_old"):
        raise MigrationRejected("unknown_variant")
    before = _sha(source)
    cancel = cancel or (lambda: False)
    try:
        stage.open("xb").close()
    except FileExistsError:
        raise MigrationRejected("destination_exists") from None
    receipt_created = False
    try:
        with closing(_open(source, True)) as src, closing(_open(stage)) as dst:
            src.execute("BEGIN")
            _check(src)
            dst.executescript(V1.read_text(encoding="utf-8"))
            dst.executescript(TYPED.read_text(encoding="utf-8"))
            dst.execute("BEGIN IMMEDIATE")
            dst.execute("PRAGMA defer_foreign_keys=ON")
            original = _copy_v1(src, dst, cancel, _interrupt_after)
            from combination_index import populate
            for (sid,) in dst.execute("SELECT snapshot_id FROM snapshot").fetchall():
                try:
                    populate(dst, sid, cancel)
                except InterruptedError:
                    raise Cancelled() from None
            if cancel():
                raise Cancelled()
            _check(dst)
            if _fingerprints(dst) != original:
                raise MigrationRejected("row_mismatch")
            dst.commit()
        with closing(_open(stage, True)) as dst:
            _check(dst)
        if classify(stage) != "m2_typed":
            raise MigrationRejected("postcheck")
        if _sha(source) != before:
            raise MigrationRejected("source_changed")
        _offline(source)
        with _receipt(stage).open("x", encoding="utf8") as stream:
            receipt_created = True
            json.dump(dict(sourceSha256=before, stageSha256=_sha(stage)), stream, sort_keys=True)
    except BaseException:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(stage) + suffix).unlink(missing_ok=True)
        if receipt_created:
            _receipt(stage).unlink(missing_ok=True)
        raise
    return stage
