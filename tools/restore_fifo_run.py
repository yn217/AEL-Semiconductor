"""Restore a verified FIFO capture into a new, isolated Workbench project."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import evidence
import model_loader
from tools.capture_fifo_run import compare_sources, verify
from fifo_scoreboard_links import register_links
from run_fifo_sim import CASES, register


def restore(archive, fixture, destination):
    archive, fixture, destination = map(lambda p: Path(p).resolve(), (archive, fixture, destination))
    if destination.exists() or destination.is_relative_to(fixture) or destination.is_relative_to(archive):
        raise ValueError("Destination must be a new directory outside the fixture")
    report = verify(archive)
    source_model = model_loader.load(fixture, verify=True)
    comparison = compare_sources(report, source_model)
    if not comparison["sourceMatch"]:
        raise ValueError("Fixture source hashes differ: " + json.dumps(comparison))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".sael-restore-") as tmp:
        project = Path(tmp) / "project"
        shutil.copytree(fixture, project, ignore=shutil.ignore_patterns(
            ".sael-cache", ".sael-workbench", "__pycache__"))
        files = {
            "fifo_sva_verilator.sv": ("ART-FIFO-SVA-ADAPTER", "test"),
            "fifo_simulation.log": ("ART-FIFO-SIM-LOG", "log"),
            "fifo_commands.json": ("ART-FIFO-COMMANDS", "log"),
            "fifo_sva_coverage.dat": ("ART-FIFO-SVA-RAW-COVERAGE", "log"),
            "fifo_sva_coverage.json": ("ART-FIFO-SVA-COVERAGE", "coverage"),
        }
        for name, (rid, kind) in files.items():
            target = project / "verif" / name
            if target.exists() or rid in source_model.records:
                raise ValueError("Restoration would overwrite " + name)
            shutil.copyfile(archive / name, target)
            register(project, rid, kind, "verif/" + name)
        initial = model_loader.load(project)
        register_links(project, [initial.records[pid] for pid in CASES], reproduce=True)
        model = model_loader.load(project)
        if model.fatal:
            raise ValueError("Restored project failed validation")
        manifest = project / "verif/fifo_evidence.json"
        shutil.copyfile(archive / manifest.name, manifest)
        result = evidence.import_manifest(model, manifest, False, command_artifact="ART-FIFO-COMMANDS")
        if result["state"] != "current" or not result["commandDigestVerified"]:
            raise ValueError("Restored evidence is not current: " + json.dumps(result))
        # Rename only after validation. Never modify the original fixture.
        if destination.exists():
            raise ValueError("Destination was created during restoration")
        project.rename(destination)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps(restore(args.archive, args.fixture, args.destination), indent=2))
