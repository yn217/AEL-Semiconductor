"""Bound the work caused by one sidecar edit. Check against a fresh load."""
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import serve

with TemporaryDirectory() as tmp:
    project = shutil.copytree(serve.PROJECT, Path(tmp) / "project")
    before = model_loader.load(project)
    path = project / ".sael/traces/TR-RTL-003-A.json"
    record = json.loads(path.read_text("utf8"))
    record["rationale"] = "incremental edit"
    path.write_text(json.dumps(record), "utf8")
    with patch.object(model_loader, "read_object", wraps=model_loader.read_object) as read:
        after = model_loader.load(project, previous=before)
        assert [c.args[0] for c in read.call_args_list] == [project/"sael.project.yaml", path]
    assert before.snapshot_id != after.snapshot_id
    assert before.records[record["id"]]["rationale"] != record["rationale"]
    fresh = model_loader.load(project, full=True)
    assert after.snapshot_id == fresh.snapshot_id
    assert after.resolved == fresh.resolved and after.diagnostics == fresh.diagnostics
    assert after.valid_traces == fresh.valid_traces
    source = project / "rtl/sync_fifo.sv"
    lf = source.read_bytes().replace(b"\r\n", b"\n")
    source.write_bytes(lf if b"\r\n" in source.read_bytes() else lf.replace(b"\n", b"\r\n"))
    normalized = model_loader.load(project, previous=after)
    assert normalized.snapshot_id != after.snapshot_id
    assert normalized.resolved == after.resolved
    source.write_bytes(source.read_bytes().replace(b"!full", b" full"))
    changed = model_loader.load(project, previous=after)
    assert "ANC-RTL-WR-ACCEPT" not in changed.resolved
    assert "ANC-RTL-WR-ACCEPT" in after.resolved
    print("one changed record re-read, fresh rebuild matches, stale source invalidated")
