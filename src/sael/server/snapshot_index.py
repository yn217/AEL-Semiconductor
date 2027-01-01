"""Build db/index-v1.sql into a staging DB and publish it atomically (docs/20, docs/28 §3)."""

from sael.project.resources import RESOURCE_ROOT
import base64
from contextlib import closing
import hashlib
import hmac
import json
import logging
from functools import lru_cache
from itertools import zip_longest
import os
import shutil
from itertools import islice
import sqlite3
import uuid
from pathlib import Path

DDL_PATH = RESOURCE_ROOT / "contracts" / "db" / "index-v1.sql"
M2_DDL_PATH = DDL_PATH.with_name("combination-index-v2.sql")
USER_VERSION = 1
TABLES = ("snapshot", "record", "artifact", "anchor", "anchor_span", "trace", "trace_anchor",
          "pattern_checkpoint", "obligation", "checkpoint_obligation", "evidence_result", "diagnostic")
M2_TABLES = ("comb_record", "comb_table", "comb_case", "comb_case_cell", "comb_operation",
             "comb_interaction", "comb_occurrence", "comb_pair", "comb_gap")


class IndexBuildError(Exception):
    pass


class IndexBusy(IndexBuildError):
    pass


class SnapshotGone(IndexBuildError):
    """Requested snapshot is not current or the retained previous one (HTTP 404, reindex hint)."""


class CursorRejected(IndexBuildError):
    """Cursor does not belong to this snapshot/filter/sort (HTTP 400/409)."""


def _prev(db_path):
    return db_path.with_name(db_path.name + ".prev")


def _snapshot_prev(db_path):
    # Migration owns .prev while its receipt exists.
    return db_path.with_name(db_path.name + ".snapshot-prev")


def _legacy_migration_backup(db_path):
    from sael.project.index_migration import _read_receipt
    receipt = Path(str(db_path) + ".migration.json")
    backup = Path(str(db_path) + ".migration-prev")
    legacy = _prev(db_path)
    if not receipt.exists() or backup.exists() or backup.is_symlink() or not legacy.is_file() or legacy.is_symlink():
        return False
    stat = legacy.stat()
    return _retained_image_sha(legacy, stat.st_dev, stat.st_ino, stat.st_size,
                               stat.st_mtime_ns, stat.st_ctime_ns) == _read_receipt(db_path)["sourceSha256"]


@lru_cache(maxsize=32)
def _retained_image_sha(path, device, inode, size, modified, changed):
    # Legacy migration receipts require hashing the backup. Reuse the digest
    # until the file identity or metadata changes, including on read API calls.
    from sael.project.index_migration import _sha
    return _sha(path)


def _retained(db_path):
    rotated = _snapshot_prev(db_path)
    previous = rotated if _legacy_migration_backup(db_path) and rotated.exists() else _prev(db_path)
    return (db_path, previous)


def _status(db_path):
    return db_path.with_name(db_path.name + ".status")


def _record_attempt(db_path, outcome, snapshot_id, reason=None):
    tmp = _status(db_path).with_suffix(".status.tmp")
    tmp.write_text(json.dumps({"outcome": outcome, "snapshotId": snapshot_id, "reason": reason}), encoding="utf8")
    os.replace(tmp, _status(db_path))


def _retain_image(source, destination):
    """Retain an immutable published database without moving the live path."""
    try:
        os.link(source, destination)
    except OSError:
        created = False
        try:
            with source.open("rb") as src, destination.open("xb") as dst:
                created = True
                shutil.copyfileobj(src, dst, 1024 * 1024)
                dst.flush()
                os.fsync(dst.fileno())
        except BaseException:
            if created:
                destination.unlink(missing_ok=True)
            raise


def _publish(staging, live):
    """Keep the live pathname continuously available, including on replace failure."""
    previous = _snapshot_prev(live) if _legacy_migration_backup(live) else _prev(live)
    old_live = live.with_name(live.name + ".publish-live")
    old_previous = live.with_name(live.name + ".publish-prev")
    for path in (old_live, old_previous):
        if path.exists():
            path.unlink()
    rotated = False
    try:
        if live.exists():
            _retain_image(live, old_live)
            if previous.exists():
                _retain_image(previous, old_previous)
            os.replace(old_live, previous)
            rotated = True
        try:
            os.replace(staging, live)
        except BaseException:
            if rotated:
                if old_previous.exists():
                    os.replace(old_previous, previous)
                else:
                    previous.unlink()
            raise
    finally:
        for path in (old_live, old_previous):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                # Cleanup must not turn a committed replacement into a failed
                # publication, or hide the original replacement error. A later
                # publication retries removal before rotating any files.
                logging.getLogger(__name__).warning("Could not remove publication temporary %s", path,
                                                    exc_info=True)


def _insert(db, table, rows, cancel=None):
    rows = iter(rows)
    first = next(rows, None)
    if first is None:
        return
    cols = list(first)
    sql = f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})"
    db.execute(sql, [first[c] for c in cols])
    while batch := list(islice(rows, 1024)):
        if cancel and cancel():
            raise IndexBuildError("canceled")
        db.executemany(sql, ([row[c] for c in cols] for row in batch))


def _write(path, snapshot, tables, cancel, force_m2=False):
    if snapshot.get("state", "ready") not in ("ready", "partial"):
        raise IndexBuildError("only ready or partial snapshots may be published")
    db = sqlite3.connect(path, isolation_level=None)
    interrupted = False

    def check_sql_cancel():
        nonlocal interrupted
        interrupted = bool(cancel and cancel())
        return int(interrupted)

    if cancel:
        # SQLite's integrity check and projection queries can run for a long
        # time between Python batches. Interrupt those statements as well.
        db.set_progress_handler(check_sql_cancel, 10000)
    try:
        db.executescript(DDL_PATH.read_text(encoding="utf8"))
        from combination_index import KINDS, populate
        if db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise IndexBuildError("foreign_keys could not be enabled")
        db.execute("BEGIN")
        _insert(db, "snapshot", [dict(snapshot, state="indexing")])
        sid = snapshot["snapshot_id"]
        # Read the record stream once. Probing it with any() would consume
        # generators, losing records or retaining an entire large input.
        _insert(db, "record", (dict(r, snapshot_id=sid) for r in tables.get("record", ())), cancel)
        if cancel and cancel():
            raise IndexBuildError("canceled")
        placeholders = ",".join("?" for _ in KINDS)
        m2 = force_m2 or db.execute(f"SELECT 1 FROM record WHERE snapshot_id=? AND kind IN ({placeholders}) LIMIT 1",
                                    (sid, *KINDS)).fetchone() is not None
        if m2:
            # executescript commits the current transaction. This is an
            # unpublished staging DB, so no reader can observe the split.
            db.execute("COMMIT")
            db.executescript(M2_DDL_PATH.read_text(encoding="utf8"))
            db.execute("BEGIN")
        for table in TABLES[2:]:
            _insert(db, table, (dict(r, snapshot_id=sid) for r in tables.get(table, [])), cancel)
            if cancel and cancel():
                raise IndexBuildError("canceled")
        # Search projections can dwarf the structured rows. Batch them and
        # check cancellation between batches just like the other tables.
        _insert(db, "search_fts", (dict(snapshot_id=sid, entity_id=r["entity_id"], title=r["title"],
                body=r.get("body", ""), identifiers=r.get("identifiers", ""))
                for r in tables.get("search_fts", ())), cancel)
        if m2:
            try:
                populate(db, sid, cancel)
            except InterruptedError:
                raise IndexBuildError("canceled") from None
        bad = db.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise IndexBuildError(f"foreign_key_check failed: {bad[:5]}")
        db.execute("UPDATE snapshot SET state=? WHERE snapshot_id=?", (snapshot.get("state", "ready"), sid))
        db.execute("COMMIT")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise IndexBuildError("integrity_check failed")
        db.execute(f"PRAGMA user_version = {2 if m2 else USER_VERSION}")
    except sqlite3.OperationalError:
        if interrupted:
            raise IndexBuildError("canceled") from None
        raise
    finally:
        db.close()
    fd = os.open(path, os.O_RDWR)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def build_index(db_path, snapshot, tables, cancel=None, before_publish=None, *, force_m2=False):
    """Serialize builds with migration activation and rollback for this database."""
    from sael.project.index_migration import MigrationRejected, _switch_lock

    db_path = Path(db_path)
    try:
        with _switch_lock(db_path):
            return _build_index(db_path, snapshot, tables, cancel, before_publish, force_m2=force_m2)
    except MigrationRejected as exc:
        if exc.code == "switch_busy":
            raise IndexBusy("index migration or build is running") from exc
        raise


def _build_index(db_path, snapshot, tables, cancel=None, before_publish=None, *, force_m2=False):
    """Write a complete DB beside db_path and os.replace it in. On any failure the old DB stays."""
    db_path = Path(db_path)
    lock = db_path.with_name(db_path.name + ".lock")
    staging = db_path.with_name(db_path.name + ".staging")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise IndexBusy("another index build is running") from None
    os.close(fd)
    try:
        try:
            _record_attempt(db_path, "indexing", snapshot["snapshot_id"])
            if staging.exists():
                staging.unlink()
            _write(staging, snapshot, tables, cancel, force_m2)
            if before_publish:
                before_publish()
            if cancel and cancel():
                raise IndexBuildError("canceled")
            # A repeated build of the current snapshot must not evict the
            # previous snapshot. Reusing an ID for different data also breaks
            # cursors already issued for that immutable snapshot.
            current_matches = False
            for retained in _retained(db_path):
                if not retained.exists():
                    continue
                with closing(_open_ro(retained)) as db:
                    row = db.execute("SELECT snapshot_id FROM snapshot").fetchone()
                if row and row[0] == snapshot["snapshot_id"]:
                    if not same_logical_content(staging, retained, cancel=cancel):
                        raise IndexBuildError("snapshot ID already identifies different content")
                    current_matches = retained == db_path
                    break
            # Comparing retained databases can take substantial time. A cancel
            # accepted during that comparison must still prevent publication.
            if cancel and cancel():
                raise IndexBuildError("canceled")
            if current_matches:
                staging.unlink()
            else:
                _publish(staging, db_path)
        except BaseException as exc:
            try:
                _record_attempt(db_path, "failed", snapshot["snapshot_id"], type(exc).__name__)
            except OSError:
                # Preserve the original failure if the status file cannot be written.
                pass
            for suffix in ("", "-journal", "-wal", "-shm"):
                p = staging.with_name(staging.name + suffix)
                if p.exists():
                    p.unlink()
            raise
        # Publication is already committed. A status-file failure must not
        # report a failed build or imply that the previous database is live.
        try:
            _record_attempt(db_path, "published", snapshot["snapshot_id"])
        except OSError:
            logging.getLogger(__name__).warning(
                "Snapshot %s published, but build status could not be recorded",
                snapshot["snapshot_id"], exc_info=True)
    finally:
        lock.unlink()
    return db_path


def logical_dump(db_path):
    """Content of every table except snapshot.created_at, order-independent, for rebuild comparison."""
    db = _open_ro(db_path)
    try:
        out = {}
        version = db.execute("PRAGMA user_version").fetchone()[0]
        for t in TABLES + ("search_fts",) + (M2_TABLES if version >= 2 else ()):
            cur = db.execute(f"SELECT * FROM {t}")
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur]
            if t == "snapshot":
                for r in rows:
                    r.pop("created_at")
            out[t] = sorted(json.dumps(r, sort_keys=True) for r in rows)
        out["user_version"] = version
        return out
    finally:
        db.close()


def same_logical_content(left, right, cancel=None):
    """Compare retained snapshots without materializing every row in Python."""
    with closing(_open_ro(left)) as a, closing(_open_ro(right)) as b:
        interrupted = False

        def progress():
            nonlocal interrupted
            interrupted = bool(cancel and cancel())
            return int(interrupted)

        if cancel:
            a.set_progress_handler(progress, 10000)
            b.set_progress_handler(progress, 10000)
        try:
            return _compare_databases(a, b, cancel)
        except sqlite3.OperationalError:
            if interrupted:
                raise IndexBuildError("canceled") from None
            raise


def _compare_databases(a, b, cancel):
    version = a.execute("PRAGMA user_version").fetchone()[0]
    if version != b.execute("PRAGMA user_version").fetchone()[0]:
        return False
    missing = object()
    for table in TABLES + ("search_fts",) + (M2_TABLES if version >= 2 else ()):
        if cancel and cancel():
            raise IndexBuildError("canceled")
        columns = [c[0] for c in a.execute(f"SELECT * FROM {table} LIMIT 0").description]
        other = [c[0] for c in b.execute(f"SELECT * FROM {table} LIMIT 0").description]
        if columns != other:
            return False
        selected = [c for c in columns if table != "snapshot" or c != "created_at"]
        quote = lambda c: '"' + c.replace('"', '""') + '"'
        quoted = ", ".join(map(quote, selected))
        # Primary keys give a total order without sorting potentially large
        # JSON payloads. FTS has no key, so retain the full-row ordering.
        primary = sorted((row[5], row[1]) for row in a.execute(f"PRAGMA table_info({table})")
                         if row[5] and row[1] in selected)
        order = ", ".join(quote(name) for _, name in primary) if primary else quoted
        query = f"SELECT {quoted} FROM {table} ORDER BY {order}"
        for position, (x, y) in enumerate(zip_longest(a.execute(query), b.execute(query), fillvalue=missing)):
            if position % 1024 == 0 and cancel and cancel():
                raise IndexBuildError("canceled")
            if x is missing or y is missing or any(type(v) is not type(w) or v != w for v, w in zip(x, y)):
                return False
    return True


def _open_ro(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _find(db_path, snapshot_id):
    db_path = Path(db_path)
    unreadable = False
    for p in _retained(db_path):
        if p.exists():
            db = None
            try:
                db = _open_ro(p)
                row = db.execute("SELECT state FROM snapshot WHERE snapshot_id=?", (snapshot_id,)).fetchone()
            except (OSError, sqlite3.Error):
                if db is not None:
                    db.close()
                unreadable = True
                continue
            if row and row[0] in ("ready", "partial"):
                return db, row[0]
            db.close()
    if unreadable:
        raise IndexBuildError("retained snapshot index is unreadable; inspect index status")
    raise SnapshotGone(f"snapshot {snapshot_id} is no longer retained; reindex")


def status(db_path):
    """Report publication and attempt independently, even if either is damaged."""
    db_path = Path(db_path)
    current, last, problems = None, None, []
    if db_path.exists():
        try:
            with closing(_open_ro(db_path)) as db:
                row = db.execute("SELECT snapshot_id,state FROM snapshot").fetchone()
                if row and row[0] and row[1] in ("ready", "partial"):
                    current = {"snapshotId": row[0], "state": row[1]}
                else:
                    problems.append("invalid_snapshot_state")
        except (OSError, sqlite3.Error):
            problems.append("unreadable_snapshot")
    if _status(db_path).exists():
        try:
            candidate = json.loads(_status(db_path).read_text(encoding="utf8"))
            if (not isinstance(candidate, dict) or candidate.get("outcome") not in
                    ("indexing", "published", "failed") or not isinstance(candidate.get("snapshotId"), str)):
                raise ValueError("invalid status")
            last = candidate
        except (OSError, UnicodeError, ValueError):
            problems.append("unreadable_attempt_status")
    lock_present = db_path.with_name(db_path.name + ".lock").exists()
    return {"current": current, "lastAttempt": last, "problems": problems,
            "buildLockPresent": lock_present,
            "latestSucceeded": bool(not problems and not lock_present and last and last["outcome"] == "published"
                                    and current and current["snapshotId"] == last["snapshotId"])}


def recover_interrupted(db_path, *, apply=False, workbench_stopped=False):
    """Inspect or quarantine abandoned build files without replacing published indexes."""
    from sael.project.index_migration import MigrationRejected, _switch_lock

    db_path = Path(db_path)
    marker = db_path.with_name(db_path.name + ".lock")
    staging = db_path.with_name(db_path.name + ".staging")
    candidates = [staging.with_name(staging.name + suffix) for suffix in ("", "-journal", "-wal", "-shm")]
    publish_live = db_path.with_name(db_path.name + ".publish-live")
    publish_prev = db_path.with_name(db_path.name + ".publish-prev")
    candidates.extend((publish_live, publish_prev))
    candidates.append(marker)

    def inspect():
        for path in [db_path, _status(db_path), _status(db_path).with_suffix(".status.tmp"), *candidates]:
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise IndexBuildError("unsafe build file")
        return [path for path in candidates if path.exists()]

    if not apply:
        return {"files": [p.name for p in inspect()], "applied": False, "status": status(db_path)}
    if not workbench_stopped:
        raise IndexBuildError("stop the Workbench before applying recovery")
    try:
        with _switch_lock(db_path):
            files = inspect()
            if not marker.exists():
                if files:
                    raise IndexBuildError("build marker missing; inspect staging manually")
                return {"files": [], "applied": False, "status": status(db_path)}
            # A crash between rotating the previous image and replacing live
            # leaves live and prev identical. Restore the older retained image
            # before quarantining publication temporaries.
            previous = _snapshot_prev(db_path) if _legacy_migration_backup(db_path) else _prev(db_path)
            if previous.is_symlink() or (previous.exists() and not previous.is_file()):
                raise IndexBuildError("unsafe retained snapshot")
            if publish_prev.exists() and db_path.exists() and previous.exists():
                def identity(path):
                    with closing(_open_ro(path)) as db:
                        return db.execute("SELECT project_id, snapshot_id, state FROM snapshot").fetchone()
                try:
                    live_id, prev_id, backup_id = map(identity, (db_path, previous, publish_prev))
                except sqlite3.Error as exc:
                    raise IndexBuildError("unreadable publication backup") from exc
                if (not live_id or not prev_id or not backup_id or
                        live_id[0] != backup_id[0] or backup_id[2] not in ("ready", "partial")):
                    raise IndexBuildError("invalid publication backup")
                if live_id == prev_id:
                    os.replace(publish_prev, previous)
                    files = [path for path in files if path != publish_prev]
            last = status(db_path)["lastAttempt"] or {}
            _record_attempt(db_path, "failed", last.get("snapshotId", "unknown"), "interrupted")
            token = uuid.uuid4().hex
            moved = []
            # Move the marker last so an interrupted recovery cannot imply success.
            for path in files:
                destination = path.with_name(path.name + ".quarantine-" + token)
                path.rename(destination)
                moved.append(destination.name)
            return {"files": moved, "applied": True, "status": status(db_path)}
    except MigrationRejected as exc:
        if exc.code == "switch_busy":
            raise IndexBusy("index migration or build is running") from exc
        raise


def _sign(secret, payload):
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()[:32]


def list_records(db_path, snapshot_id, secret, kind=None, cursor=None, limit=100):
    """Stable entity_id-ordered page pinned to one snapshot; cursor is bound to snapshot+filter+sort."""
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit must be 1..500")
    binding = json.dumps([snapshot_id, kind, "entity_id"])
    after = ""
    if cursor is not None:
        try:
            raw = base64.b64decode(cursor.encode(), altchars=b"-_", validate=True).decode()
            sig, after = raw.split(":", 1)
        except (ValueError, UnicodeError, AttributeError):
            raise CursorRejected("malformed cursor") from None
        if not hmac.compare_digest(sig, _sign(secret, binding + after)):
            raise CursorRejected("cursor belongs to another snapshot or filter")
    db, _ = _find(db_path, snapshot_id)
    try:
        sql = "SELECT entity_id,kind,title,revision FROM record WHERE snapshot_id=? AND entity_id>?"
        args = [snapshot_id, after]
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        rows = db.execute(sql + " ORDER BY entity_id LIMIT ?", args + [limit + 1]).fetchall()
    finally:
        db.close()
    nxt = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1][0]
        nxt = base64.urlsafe_b64encode(f"{_sign(secret, binding + last)}:{last}".encode()).decode()
    return {"snapshotId": snapshot_id,
            "items": [dict(zip(("entityId", "kind", "title", "revision"), r)) for r in rows],
            "nextCursor": nxt}
