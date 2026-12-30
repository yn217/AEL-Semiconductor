"""Create a disposable AXI Workbench copy with versioned source inspection evidence.

This runs source-link inspection only. It does not run RTL or SVA.
The destination must not exist and the source is never modified.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import evidence
import model_loader
from sael.verification.axi_arbiter_workbench import inspect_arbiter, evidence_manifest, receipt_bytes


def create_project(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination == source or source in destination.parents:
        raise ValueError("Destination must be outside the source project")
    if destination.exists():
        raise ValueError("Destination already exists")
    model = model_loader.load(source)
    if model.config.get("projectId") != "EVAL-AXI-WRITE-ARBITER":
        raise ValueError("Expected an AXI write arbiter project")
    # Check source links before creating a copy.
    inspect_arbiter(model)
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
    model = model_loader.load(destination)
    started = datetime.now(timezone.utc).isoformat()
    receipt = inspect_arbiter(model)
    ended = datetime.now(timezone.utc).isoformat()
    raw = receipt_bytes(receipt)
    artifact_id, run_id = "ART-STRUCTURAL-INSPECTION", "AWA-STRUCTURAL-01"
    relative = "verif/structural-inspection.log"
    artifact = dict(schemaVersion=1, kind="Artifact", id=artifact_id, title="AXI source inspection receipt",
                    revision=1, lifecycle="draft", owner="fixture", artifactKind="log", path=relative,
                    contentHash=sha256(raw).hexdigest(), profiles=["default"])
    with (destination / relative).open("xb") as output:
        output.write(raw)
    with (destination / ".sael/artifacts" / (artifact_id + ".json")).open("x", encoding="utf8") as output:
        json.dump(artifact, output, ensure_ascii=False, indent=2)
    model = model_loader.load(destination)
    run = evidence_manifest(model, receipt, artifact_id, run_id, started, ended)
    result = evidence.import_record(model, run, False)
    return dict(project=str(destination), **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "examples/axi_write_arbiter")
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(create_project(args.source, args.destination), ensure_ascii=False))


if __name__ == "__main__":
    main()
