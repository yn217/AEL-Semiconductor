"""Build a new local derived index without overwriting an existing file."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import model_loader
import snapshot_index


def build(model, relative):
    destination = model_loader.safe_path(model.root, relative)
    if destination.exists():
        raise ValueError("Index destination already exists")
    if model.fatal:
        raise ValueError("Invalid project")
    destination.parent.mkdir(parents=True, exist_ok=True)
    records = []
    for key, record in model.records.items():
        path = model.paths.get(key)
        records.append(dict(entity_id=key, kind=record["kind"], title=record.get("title", key),
                            revision=record.get("revision", 1), content_digest=model_loader.digest(record),
                            source_path=path.relative_to(model.root).as_posix() if path else "record:" + key,
                            json=json.dumps(record, ensure_ascii=False, separators=(",", ":"))))
    snapshot = dict(snapshot_id=model.snapshot_id, project_id=model.config["projectId"],
                    revision=model.config.get("revision", "local"), dirty=0, profile_id=model.profile,
                    profile_digest=model_loader.digest(model.profiles[model.profile]), parser_version="sael",
                    schema_version=1, created_at=datetime.now(timezone.utc).isoformat())
    with TemporaryDirectory(dir=destination.parent) as folder:
        stage = Path(folder) / "index.sqlite3"
        try:
            snapshot_index.build_index(stage, snapshot, {"record": records}, force_m2=True)
        except snapshot_index.IndexBuildError as exc:
            raise ValueError(str(exc)) from exc
        os.link(stage, destination)
    return dict(path=relative, snapshotId=model.snapshot_id, records=len(records))
