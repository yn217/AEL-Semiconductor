"""Local EDA import history. Stores provenance and results, never raw report bytes."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from . import eda_adapter


class ImportJournal:
    """Serialize registration and retain failed attempts without replacing prior evidence."""

    def __init__(self, path, *, read_only=False):
        self.path = Path(path)
        self.read_only = read_only
        if not read_only:
            with closing(self._db()) as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS imports (
                        id TEXT PRIMARY KEY, digest TEXT NOT NULL, result TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS attempts (
                        ordinal INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, digest TEXT,
                        result TEXT NOT NULL, artifacts TEXT NOT NULL
                    );
                """)

    def _db(self):
        path = self.path.resolve().as_uri() + "?mode=ro" if self.read_only else self.path
        db = sqlite3.connect(path, timeout=30, uri=self.read_only)
        db.row_factory = sqlite3.Row
        return db

    def import_report(self, manifest, files, capability, context, *, dry_run=False,
                      complete=True, tool_error=None):
        if self.read_only:
            raise PermissionError("Read-only import journal")
        if not isinstance(manifest, dict):
            return eda_adapter.import_report(manifest, files, capability, context, {}, dry_run=dry_run)
        key = manifest.get("runId") or manifest.get("importId")
        key = key if isinstance(key, str) else None
        digest = eda_adapter.manifest_digest(manifest)
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT digest,result FROM imports WHERE id=?", (key,)).fetchone()
            store = {key: dict(manifestDigest=row["digest"], result=json.loads(row["result"]))} if row else {}
            result = eda_adapter.import_report(manifest, files, capability, context, store, dry_run=dry_run,
                                               complete=complete, tool_error=tool_error)
            if not dry_run:
                if key and key in store and not row:
                    db.execute("INSERT INTO imports VALUES (?,?,?)",
                               (key, digest, json.dumps(store[key]["result"], allow_nan=False)))
                artifacts = manifest.get("inputArtifacts", [])
                artifacts = [{k: a[k] for k in eda_adapter.RAW_FIELDS if k in a}
                             for a in artifacts if isinstance(a, dict)] if isinstance(artifacts, list) else []
                db.execute("INSERT INTO attempts(id,digest,result,artifacts) VALUES (?,?,?,?)",
                           (key, digest, json.dumps(result, allow_nan=False), json.dumps(artifacts)))
        return result

    def history(self, context, *, offset=0, size=50):
        if type(offset) is not int or offset < 0 or type(size) is not int or not 1 <= size <= 100:
            raise ValueError("Invalid history page")
        with closing(self._db()) as db:
            rows = db.execute("SELECT * FROM attempts ORDER BY ordinal DESC LIMIT ? OFFSET ?",
                              (size + 1, offset)).fetchall()
        items = []
        for row in rows[:size]:
            result = json.loads(row["result"])
            items.append(dict(ordinal=row["ordinal"], runId=row["id"], manifestDigest=row["digest"],
                              state=result["state"], scopeState=eda_adapter.judgment(result, context),
                              diagnostics=result.get("diagnostics", []), rawArtifacts=json.loads(row["artifacts"]),
                              replayed=result.get("replayed", False)))
        return dict(items=items, nextOffset=offset + size if len(rows) > size else None)
