"""Capture an already imported, current FIFO simulation run without changing it."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import evidence
import model_loader

FILES = ("fifo_evidence.json", "fifo_commands.json", "fifo_simulation.log",
         "fifo_sva_coverage.dat", "fifo_sva_coverage.json", "fifo_sva_verilator.sv")


def verify(directory):
    """Check archive integrity and internal references; freshness is separate."""
    directory = Path(directory)
    report = json.loads((directory / "capture.json").read_bytes())
    if set(report["files"]) != set(FILES):
        raise ValueError("Unexpected capture file list")
    for name in FILES:
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != report["files"][name]:
            raise ValueError("Capture digest mismatch: " + name)
    run = json.loads((directory / "fifo_evidence.json").read_bytes())
    commands = json.loads((directory / "fifo_commands.json").read_bytes())
    coverage = json.loads((directory / "fifo_sva_coverage.json").read_bytes())
    command_digest = hashlib.sha256(json.dumps(commands, separators=(",", ":")).encode()).hexdigest()
    if (run["runId"] != report["runId"] or run["inputs"] != report["inputs"]
            or command_digest != run["inputs"]["commandDigest"]
            or coverage["rawSha256"] != report["files"]["fifo_sva_coverage.dat"]):
        raise ValueError("Capture references disagree")
    return report


def compare_sources(report, model):
    """Compare archived input files with a project, without asserting run freshness."""
    if getattr(model, "fatal", False) or not report.get("sourceHashes"):
        raise ValueError("A valid project and captured source hashes are required")
    current = {rid: source.hash for rid, source in model.sources.items()
               if model.records[rid].get("artifactKind") in {"spec", "rtl", "test", "uvm", "sva", "checker"}}
    captured = report["sourceHashes"]
    generated = {"ART-FIFO-SVA-ADAPTER"}
    shared = set(current) & set(captured)
    changed = sorted(rid for rid in shared if current[rid] != captured[rid])
    missing = sorted(set(captured) - set(current) - generated)
    added = sorted(set(current) - set(captured))
    return dict(sourceMatch=not (changed or missing or added), changed=changed,
                missing=missing, added=added,
                generatedOnly=sorted(set(captured) & generated),
                runFreshness="unverified",
                note="Source hashes only. Profile, trace, commands and generated adapter require separate validation.")


def capture(project, output):
    project, output = Path(project).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError("Output must be a new directory")
    model = model_loader.load(project)
    run = model.records.get("EV-FIFO-VERILATOR")
    if not run or model.runs.get(run["id"]) != "current" or run["provenance"] != "real":
        raise ValueError("A current imported real FIFO run is required")
    evidence.verify_command_artifact(model, run, run["commandArtifactId"])
    manifest = (project / "verif/fifo_evidence.json").read_bytes()
    if json.loads(manifest) != run:
        raise ValueError("Manifest differs from imported run")
    files = {name: (project / "verif" / name).read_bytes() for name in FILES}
    for aid in run["artifacts"]:
        source = model.sources.get(aid)
        if source is None or aid in model.stale:
            raise ValueError("Missing or stale run artifact: " + aid)
        name = source.path.name
        if name not in files or hashlib.sha256(files[name]).hexdigest() != source.hash:
            raise ValueError("Uncaptured or changed run artifact: " + aid)
    inputs = {rid: source.hash for rid, source in model.sources.items()
              if model.records[rid].get("artifactKind") in {"spec", "rtl", "test", "uvm", "sva", "checker"}}
    report = dict(runId=run["runId"], tool=run["tool"], startedAt=run["startedAt"],
                  endedAt=run["endedAt"], provenance=run["provenance"], state="current",
                  scope="isolated project with generated scoreboard links and Verilator SVA adapter",
                  inputs=run["inputs"], sourceHashes=inputs,
                  files={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    output.mkdir(parents=True)
    for name, data in files.items():
        (output / name).write_bytes(data)
    (output / "capture.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--compare-project", type=Path, help="Compare archive source hashes with a project")
    args = parser.parse_args()
    if args.compare_project:
        if args.output:
            parser.error("--compare-project cannot be combined with capture output")
        report = verify(args.project)
        result = compare_sources(report, model_loader.load(args.compare_project, verify=True))
        print(json.dumps(result, indent=2))
        sys.exit(0 if result["sourceMatch"] else 1)
    print(json.dumps(verify(args.project) if args.output is None else capture(args.project, args.output), indent=2))
