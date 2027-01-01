"""Derived index migration onto a COPY (REM-020 / D05). Never activates a stage.

The source DB is opened read-only and is never modified. The result is an
unpublished stage file; cancel/failure removes only the stage this call made.
"""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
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


def _sha(path, cancel=None):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if cancel and cancel():
                raise Cancelled()
            h.update(chunk)
    if cancel and cancel():
        raise Cancelled()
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


def _fingerprints(db, cancel=None):
    with _cancellable_sql(db, cancel):
        return _fingerprint_rows(db, cancel)


def _fingerprint_rows(db, cancel):
    result = {}
    for table, cols in _v1_tables().items():
        order = ",".join(str(i + 1) for i in range(len(cols)))
        h = hashlib.sha256()
        cursor = db.execute(f"SELECT {','.join(cols)} FROM {table} ORDER BY {order}")
        while rows := cursor.fetchmany(1000):
            if cancel and cancel():
                raise Cancelled()
            for row in rows:
                raw = repr(row).encode("utf8")
                h.update(len(raw).to_bytes(8, "big"))
                h.update(raw)
        result[table] = h.hexdigest()
    return result


def _preserve_m2_projections(src, dst, cancel):
    """Retain materialized cases and review state, and detect lost old links.

    An old index may legitimately be partial. Only rows actually present in
    that index must survive the rebuild.
    """
    def batches(sql):
        cursor = src.execute(sql)
        while rows := cursor.fetchmany(1000):
            if cancel():
                raise Cancelled()
            yield rows

    for table, columns in (
        ("comb_case", "snapshot_id,table_id,case_id,ordinal,evaluation_digest,json"),
        ("comb_case_cell", "snapshot_id,table_id,case_id,output_id,specification_state,json"),
    ):
        marks = ",".join("?" for _ in columns.split(","))
        for rows in batches(f"SELECT {columns} FROM {table}"):
            dst.executemany(f"INSERT INTO {table}({columns}) VALUES({marks})", rows)

    for rows in batches("SELECT snapshot_id,gap_id,review_state,disposition,head_action_id,json FROM comb_gap"):
        changed = dst.executemany("""UPDATE comb_gap SET review_state=?,disposition=?,head_action_id=?,json=?
            WHERE snapshot_id=? AND gap_id=?""", ((state, disposition, action, raw, sid, gap)
            for sid, gap, state, disposition, action, raw in rows)).rowcount
        if changed != len(rows):
            raise MigrationRejected("projection_mismatch")

    # Compare only common fields. In particular, semantic keys can change
    # with the canonicalization version without changing the occurrence links.
    for table, columns in (
        ("comb_record", "snapshot_id,entity_id,kind,revision,content_digest,json"),
        ("comb_table", "snapshot_id,table_id"),
        ("comb_operation", "snapshot_id,operation_id"),
        ("comb_interaction", "snapshot_id,case_id"),
        ("comb_occurrence", "snapshot_id,case_id,occurrence_id,operation_id,phase_id"),
        ("comb_pair", "snapshot_id,case_id,relation_kind,operation_a,operation_b"),
    ):
        # Compare sets in SQLite rather than issuing a query per old row.
        # The temporary table can spill to disk for large historical indexes.
        dst.execute(f"CREATE TEMP TABLE migration_compare AS SELECT {columns} FROM {table} WHERE 0")
        try:
            marks = ",".join("?" for _ in columns.split(","))
            for rows in batches(f"SELECT {columns} FROM {table}"):
                dst.executemany(f"INSERT INTO migration_compare VALUES({marks})", rows)
            dst.set_progress_handler(lambda: int(bool(cancel())), 10000)
            try:
                missing = dst.execute(f"SELECT {columns} FROM migration_compare EXCEPT "
                                      f"SELECT {columns} FROM {table} LIMIT 1").fetchone()
            except sqlite3.OperationalError:
                if cancel():
                    raise Cancelled() from None
                raise
            finally:
                dst.set_progress_handler(None, 0)
            if missing:
                raise MigrationRejected("projection_mismatch")
        finally:
            dst.execute("DROP TABLE migration_compare")


@contextmanager
def _cancellable_sql(db, cancel=None):
    stopped = False

    def progress():
        nonlocal stopped
        stopped = bool(cancel and cancel())
        return int(stopped)

    if cancel and cancel():
        raise Cancelled()
    if cancel:
        db.set_progress_handler(progress, 10000)
    try:
        yield
    except sqlite3.OperationalError as exc:
        if stopped:
            raise Cancelled() from exc
        raise
    finally:
        if cancel:
            db.set_progress_handler(None, 0)


def _check(db, cancel=None):
    with _cancellable_sql(db, cancel):
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise MigrationRejected("integrity")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise MigrationRejected("foreign_key")


def _prev(live):
    """Keep migration recovery separate from the normal snapshot .prev."""
    backup = Path(str(live) + ".migration-prev")
    if backup.exists() or backup.is_symlink():
        return backup
    legacy = Path(str(live) + ".prev")
    # Recover an already published or interrupted legacy switch only when
    # its receipt identifies this exact image. Never claim a snapshot backup.
    for receipt_owner in (live, _rolled_back(live)):
        if _receipt(receipt_owner).is_file() and legacy.is_file() and not legacy.is_symlink():
            receipt = _read_receipt(receipt_owner)
            if _sha(legacy) == receipt["sourceSha256"]:
                return legacy
    return backup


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
        if set(data) not in ({"sourceSha256", "stageSha256"}, {"sourceSha256", "stageSha256", "stagePath"}):
            raise ValueError()
        return data
    except (OSError, ValueError, TypeError):
        raise MigrationRejected("migration_receipt_required") from None


@contextmanager
def _switch_lock(live):
    """Keep a stable lock inode; the OS releases the lock if the process stops."""
    path = Path(str(live) + ".migration.lock")
    if path.is_symlink():
        raise MigrationRejected("unsafe_database_path")
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise MigrationRejected("switch_busy") from None
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise MigrationRejected("switch_busy") from None
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _receipt_matches(receipt, old, new, stage=None):
    return (receipt["sourceSha256"] == _sha(old) and receipt["stageSha256"] == _sha(new)
            and (stage is None or "stagePath" not in receipt
                 or receipt["stagePath"] == Path(stage).resolve().as_posix()))


def _retain_switch_image(source, destination):
    """Publish a complete backup image; interrupted copies never occupy its name."""
    import shutil
    import tempfile
    if destination.exists() or destination.is_symlink():
        raise MigrationRejected("destination_exists")
    try:
        os.link(source, destination)
        return
    except FileExistsError:
        raise MigrationRejected("destination_exists") from None
    except OSError:
        pass
    fd, name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".copy", dir=destination.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as dst, source.open("rb") as src:
            shutil.copyfileobj(src, dst, 1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        if _sha(temporary) != _sha(source):
            raise MigrationRejected("migration_basis_changed")
        if destination.exists() or destination.is_symlink():
            raise MigrationRejected("destination_exists")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def activate(live, stage):
    """Publish or recover a verified stage, serializing switches across processes."""
    live, stage = Path(live), Path(stage)
    with _switch_lock(live):
        return _activate(live, stage)


def _activate(live, stage):
    prev = _prev(live)
    # A lost response after publication may be replayed for the same stage.
    if live.is_file() and not stage.exists() and prev.is_file() and _receipt(live).is_file():
        _regular_image(live)
        _regular_image(prev)
        _offline(live)
        _offline(prev)
        receipt = _read_receipt(live)
        if ("stagePath" in receipt and receipt["stagePath"] == stage.resolve().as_posix()
                and classify(live) == "m2_typed" and classify(prev) in ("v1", "m2_old")
                and _receipt_matches(receipt, prev, live, stage)):
            return live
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
    stage_receipt, live_receipt = _receipt(stage), _receipt(live)
    if prev.exists() or prev.is_symlink():
        _regular_image(prev)
        _offline(prev)
        if _sha(prev) != _sha(live):
            raise MigrationRejected("prev_exists")
        # A prior attempt retained the old image before stopping.
        if stage_receipt.exists() and live_receipt.exists():
            raise MigrationRejected("receipt_exists")
        receipt = _read_receipt(stage if stage_receipt.exists() else live)
        if not _receipt_matches(receipt, live, stage, stage):
            raise MigrationRejected("migration_basis_changed")
        if stage_receipt.exists():
            os.replace(stage_receipt, live_receipt)
        os.replace(stage, live)
        return live
    if not _unused(prev):
        raise MigrationRejected("prev_namespace_exists")
    if live_receipt.exists() or live_receipt.is_symlink():
        raise MigrationRejected("receipt_exists")
    receipt = _read_receipt(stage)
    if not _receipt_matches(receipt, live, stage, stage):
        raise MigrationRejected("migration_basis_changed")
    _retain_switch_image(live, prev)
    try:
        if not _receipt_matches(receipt, live, stage, stage) or _sha(prev) != receipt["sourceSha256"]:
            raise MigrationRejected("migration_basis_changed")
        os.replace(stage_receipt, live_receipt)
        os.replace(stage, live)
    except BaseException:
        # A failure may be reported after a rename took effect. Only undo the
        # preparation when the old live image and the stage still exist.
        if stage.exists() and live.is_file() and prev.is_file() and _sha(live) == receipt["sourceSha256"]:
            if live_receipt.exists() and not stage_receipt.exists():
                os.replace(live_receipt, stage_receipt)
            if stage_receipt.exists() and _sha(prev) == receipt["sourceSha256"]:
                prev.unlink(missing_ok=True)
        raise
    return live


def rollback(live):
    """Restore the old file, recovering interrupted rollback where possible."""
    live = Path(live)
    with _switch_lock(live):
        return _rollback(live)


def _rollback(live):
    prev, kept = _prev(live), _rolled_back(live)
    if not prev.exists():
        if live.is_file() and kept.is_file() and _receipt(kept).is_file():
            _regular_image(live)
            _regular_image(kept)
            _offline(live)
            _offline(kept)
            receipt = _read_receipt(kept)
            if (classify(live) in ("v1", "m2_old") and classify(kept) == "m2_typed"
                    and _receipt_matches(receipt, live, kept)):
                return live
        raise MigrationRejected("no_prev")
    _regular_image(prev)
    _regular_image(live)
    _offline(live)
    _offline(prev)
    if classify(prev) not in ("v1", "m2_old"):
        raise MigrationRejected("prev_not_old")
    if classify(live) != "m2_typed":
        raise MigrationRejected("live_not_typed")
    live_receipt, kept_receipt = _receipt(live), _receipt(kept)
    if kept.exists() or kept.is_symlink():
        _regular_image(kept)
        _offline(kept)
        if _sha(kept) != _sha(live):
            raise MigrationRejected("rolledback_exists")
        if live_receipt.exists() and kept_receipt.exists():
            raise MigrationRejected("receipt_exists")
        receipt = _read_receipt(live if live_receipt.exists() else kept)
        if not _receipt_matches(receipt, prev, live):
            raise MigrationRejected("migration_basis_changed")
        if live_receipt.exists():
            os.replace(live_receipt, kept_receipt)
        os.replace(prev, live)
        return live
    if not _unused(kept):
        raise MigrationRejected("rolledback_namespace_exists")
    receipt = _read_receipt(live)
    if not _receipt_matches(receipt, prev, live):
        raise MigrationRejected("migration_basis_changed")
    _retain_switch_image(live, kept)
    try:
        if not _receipt_matches(receipt, prev, live) or _sha(kept) != receipt["stageSha256"]:
            raise MigrationRejected("migration_basis_changed")
        os.replace(live_receipt, kept_receipt)
        os.replace(prev, live)
    except BaseException:
        if prev.exists() and live.is_file() and kept.is_file() and _sha(live) == receipt["stageSha256"]:
            if kept_receipt.exists() and not live_receipt.exists():
                os.replace(kept_receipt, live_receipt)
            if live_receipt.exists() and _sha(kept) == receipt["stageSha256"]:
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
    cancel = cancel or (lambda: False)
    before = _sha(source, cancel)
    try:
        stage.open("xb").close()
    except FileExistsError:
        raise MigrationRejected("destination_exists") from None
    receipt_created = False
    try:
        with closing(_open(source, True)) as src, closing(_open(stage)) as dst:
            src.execute("BEGIN")
            _check(src, cancel)
            dst.executescript(V1.read_text(encoding="utf-8"))
            dst.executescript(TYPED.read_text(encoding="utf-8"))
            dst.execute("BEGIN IMMEDIATE")
            dst.execute("PRAGMA defer_foreign_keys=ON")
            original = _copy_v1(src, dst, cancel, _interrupt_after)
            from combination_index import populate
            for (sid,) in dst.execute("SELECT snapshot_id FROM snapshot"):
                try:
                    populate(dst, sid, cancel)
                except InterruptedError:
                    raise Cancelled() from None
            if variant == "m2_old":
                try:
                    _preserve_m2_projections(src, dst, cancel)
                except sqlite3.IntegrityError:
                    raise MigrationRejected("projection_mismatch") from None
            if cancel():
                raise Cancelled()
            _check(dst, cancel)
            if _fingerprints(dst, cancel) != original:
                raise MigrationRejected("row_mismatch")
            dst.commit()
        with closing(_open(stage, True)) as dst:
            _check(dst, cancel)
        if classify(stage) != "m2_typed":
            raise MigrationRejected("postcheck")
        if _sha(source, cancel) != before:
            raise MigrationRejected("source_changed")
        _offline(source)
        with _receipt(stage).open("x", encoding="utf8") as stream:
            receipt_created = True
            json.dump(dict(sourceSha256=before, stageSha256=_sha(stage, cancel), stagePath=stage.resolve().as_posix()),
                      stream, sort_keys=True)
    except BaseException:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(stage) + suffix).unlink(missing_ok=True)
        if receipt_created:
            _receipt(stage).unlink(missing_ok=True)
        raise
    return stage
