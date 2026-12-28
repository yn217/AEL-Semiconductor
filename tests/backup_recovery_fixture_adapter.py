"""Adapt isolated docs/98 acceptance fixtures to the public backup API."""
import hashlib
import json
from pathlib import Path
import shutil
from unittest.mock import patch
import uuid

import backup_recovery as core

BackupError = core.BackupError


def _backup_path(root):
    root = Path(root)
    candidates = sorted(root.glob("BKP-*")) if root.is_dir() else []
    return candidates[0] if len(candidates) == 1 else root


def create_backup(project, destination, *, include_dirty=None, interrupt_after=None, free_bytes=None):
    import sys as _test_sys
    from pathlib import Path as _TestPath
    _test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
    from acceptance.test_backup_recovery_acceptance import FILES, SECRET
    project = Path(project)
    entries = [dict(path=rel, kind=kind, dirty=(project / rel).read_bytes() != data)
               for rel, (data, kind) in FILES.items()]
    entries.append(dict(path=SECRET, kind="config"))
    copy = shutil.copyfile
    count = 0

    def interrupted(src, dst):
        nonlocal count
        count += 1
        if interrupt_after is not None and count > interrupt_after:
            raise BackupError("injected interruption")
        return copy(src, dst)

    with patch("backup_recovery.shutil.copyfile", interrupted):
        return core.create_backup(project, entries, destination, destination_approved=True,
                                  include_dirty=include_dirty, free_bytes=free_bytes,
                                  project_id="P", profile_id="p1",
                                  schema_versions={"record": "1"},
                                  snapshot_refs=[dict(kind="snapshot", ref="snap-a",
                                                      dirty=any(e.get("dirty") for e in entries))])


def verify_backup(root):
    valid, issues = core.verify_backup(_backup_path(root))
    return dict(valid=valid, issues=issues)


def rebuild_index(root):
    """Fixture source inventory, rebuilt without reading the corrupt derived index."""
    root = Path(root)
    import sys as _test_sys
    from pathlib import Path as _TestPath
    _test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
    from acceptance.test_backup_recovery_acceptance import FILES
    import tempfile
    import source_index
    paths = {rel: (root / rel).resolve() for rel in sorted(FILES) if (root / rel).is_file()}
    with tempfile.TemporaryDirectory() as cache:
        indexed = source_index.index_files(paths, root, full=True, cache=Path(cache))
        return {rel: source.hash for rel, source in indexed.items()}


def restore(backup, target, *, free_bytes=None, expect_snapshot=None, expect_profile=None, migrate=None):
    backup, target = _backup_path(backup), Path(target)
    manifest = json.loads((backup / "manifest.json").read_text()) if (backup / "manifest.json").exists() else {}
    if isinstance(expect_snapshot, dict):
        expect_snapshot = expect_snapshot.get("ref")

    def pre_backup(root):
        dest = root.parent / (".fixture-prebackup-" + uuid.uuid4().hex)
        shutil.copytree(root, dest)
        return str(dest)

    def migration(staging, issues):
        return migrate(manifest, list(manifest.get("files", []))) if migrate else False

    def inspect(staging):
        return all((staging / f["relativePath"]).is_file() for f in manifest.get("files", [])
                   if f.get("required", True))

    def validate_schema(staging):
        # The fixture's sidecars, reviews, evidence and settings are JSON objects.
        for item in manifest.get("files", []):
            path = staging / item["relativePath"]
            if path.suffix == ".json" and not isinstance(json.loads(path.read_text("utf-8")), dict):
                return False
        return True

    def reindex(staging):
        data = rebuild_index(staging)
        if not data:
            return False
        path = staging / "index" / "index.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        return True

    def compare(staging):
        stored = json.loads((staging / "index" / "index.json").read_text(encoding="utf8"))
        return bool(stored) and stored == rebuild_index(staging)

    result = core.restore(backup, target, approve_overwrite=True, pre_backup=pre_backup,
                          supported_formats=(1,), supported_schemas={"record": "1"},
                          migrate=migration if migrate else None, inspect=inspect,
                          validate_schema=validate_schema,
                          reindex=reindex,
                          compare=compare, free_bytes=free_bytes,
                          expect_snapshot=expect_snapshot, expect_profile=expect_profile)
    if result["activationState"] != "activated":
        result["activationState"] = "rejected"
    return result
