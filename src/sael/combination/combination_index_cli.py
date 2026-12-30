"""Build a new local derived index without overwriting an existing file."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import model_loader
import snapshot_index
from sael.source import snapshot_projection


def build(model, relative):
    destination = model_loader.safe_path(model.root, relative)
    if destination.exists():
        raise ValueError("Index destination already exists")
    if model.fatal:
        raise ValueError("Invalid project")
    destination.parent.mkdir(parents=True, exist_ok=True)
    snapshot, tables = snapshot_projection.project(model)
    with TemporaryDirectory(dir=destination.parent) as folder:
        stage = Path(folder) / "index.sqlite3"
        try:
            snapshot_index.build_index(stage, snapshot, tables, force_m2=True,
                                       before_publish=lambda: snapshot_projection.verify_inputs(model))
        except snapshot_index.IndexBuildError as exc:
            raise ValueError(str(exc)) from exc
        os.link(stage, destination)
    return dict(path=relative, snapshotId=model.snapshot_id, records=len(model.records))
