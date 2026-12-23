"""Derived index migration onto a COPY (REM-020 / D05). Never activates a stage.

The source DB is opened read-only and is never modified. The result is an
unpublished stage file; cancel/failure removes only the stage this call made.
"""
import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
V1 = ROOT / "contracts/db/index-v1.sql"
OLD_M2 = ROOT / "contracts/db/combination-index-candidate.sql"
TYPED = ROOT / "contracts/db/combination-index-typed-candidate.sql"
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
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _open(path, ro=False):
    uri = Path(path).resolve().as_uri() + ("?mode=ro" if ro else "?mode=rwc")
    db = sqlite3.connect(uri, uri=True)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _signature(db):
    rows = db.execute("""SELECT type,name,tbl_name,sql FROM sqlite_schema
        WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name""").fetchall()
    return (db.execute("PRAGMA user_version").fetchone()[0], rows)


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


def _v1_rows(db):
    out = {}
    for table, cols in _v1_tables().items():
        names = ",".join(cols)
        order = ",".join(str(i + 1) for i in range(len(cols)))
        out[table] = db.execute(f"SELECT {names} FROM {table} ORDER BY {order}").fetchall()
    return out


def _check(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise MigrationRejected("integrity")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise MigrationRejected("foreign_key")


def _prev(live):
    return Path(str(live) + ".prev")


def _rolled_back(live):
    return Path(str(live) + ".rolledback")


def activate(live, stage):
    """Switch `live` (v1/old M2) to a verified typed `stage`; the old file is kept as <live>.prev."""
    live, stage = Path(live), Path(stage)
    if not live.exists() or not stage.exists():
        raise MigrationRejected("missing_file")
    if classify(stage) != "m2_typed":
        raise MigrationRejected("stage_not_typed")
    if classify(live) not in ("v1", "m2_old"):
        raise MigrationRejected("live_not_old")
    with closing(_open(stage, True)) as db:
        _check(db)
    prev = _prev(live)
    if prev.exists():
        raise MigrationRejected("prev_exists")
    import os
    os.replace(live, prev)
    try:
        os.replace(stage, live)
    except BaseException:
        os.replace(prev, live)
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
    if classify(prev) not in ("v1", "m2_old"):
        raise MigrationRejected("prev_not_old")
    if not live.exists() or classify(live) != "m2_typed":
        raise MigrationRejected("live_not_typed")
    os.replace(live, kept)
    try:
        os.replace(prev, live)
    except BaseException:
        os.replace(kept, live)
        raise
    return live


def migrate_index(source, stage, cancel=None, _interrupt_after=None):
    """Build a typed-M2 stage from `source` (v1 or old M2 candidate). Returns stage path.

    Old M2 comb_* rows are not copied (they must be rebuilt); only v1 tables and
    comb_record (derived from v1 record rows) are carried over. A source already
    typed, or of unknown layout, is rejected.
    """
    source, stage = Path(source), Path(stage)
    if stage.exists():
        raise MigrationRejected("destination_exists")
    variant = classify(source)
    if variant == "m2_typed":
        raise MigrationRejected("already_typed")
    if variant not in ("v1", "m2_old"):
        raise MigrationRejected("unknown_variant")
    before = _sha(source)
    with closing(_open(source, True)) as src:
        _check(src)
        original = _v1_rows(src)
    cancel = cancel or (lambda: False)
    try:
        with closing(_open(stage)) as dst:
            dst.executescript(V1.read_text(encoding="utf-8"))
            dst.executescript(TYPED.read_text(encoding="utf-8"))
            dst.execute("BEGIN IMMEDIATE")
            dst.execute("PRAGMA defer_foreign_keys=ON")
            for table, cols in _v1_tables().items():
                if cancel():
                    raise Cancelled()
                dst.executemany(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                original[table])
                if _interrupt_after == table:
                    raise MigrationRejected("injected_stop")
            marks = ",".join("?" for _ in COMB_KINDS)
            dst.execute(f"""INSERT INTO comb_record(snapshot_id,entity_id,kind,revision,content_digest,json)
                SELECT snapshot_id,entity_id,kind,revision,content_digest,json FROM record
                WHERE kind IN ({marks})""", COMB_KINDS)
            if cancel():
                raise Cancelled()
            _check(dst)
            if _v1_rows(dst) != original:
                raise MigrationRejected("row_mismatch")
            dst.commit()
        with closing(_open(stage, True)) as dst:
            _check(dst)
        if classify(stage) != "m2_typed":
            raise MigrationRejected("postcheck")
    except BaseException:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(stage) + suffix).unlink(missing_ok=True)
        raise
    if _sha(source) != before:
        raise MigrationRejected("source_changed")
    return stage
