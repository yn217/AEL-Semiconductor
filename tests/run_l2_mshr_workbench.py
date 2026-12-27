"""Run the L2 directed bench and import source-bound evidence into a disposable project.

The existing runner executes the repository sources. A project copy must contain
those same sources. Saved bundles are never accepted as execution evidence.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import evidence
import model_loader
import run_l2_mshr_directed as directed


def digest(data):
    return sha256(data).hexdigest()


def source_state(project):
    hashes = directed.source_hashes(project)
    tb = project / "verif/l2_mshr_merge_boundaries_tb.sv"
    tb_hash = digest(tb.read_bytes().replace(b"\r\n", b"\n"))
    if hashes != directed.source_hashes(directed.RTL_DIR.parent):
        raise ValueError("Project RTL differs from runner RTL")
    if tb_hash != digest(directed.TB.read_bytes().replace(b"\r\n", b"\n")):
        raise ValueError("Project testbench differs from runner testbench")
    return hashes, tb_hash


def validate_bundle(bundle, state):
    hashes, tb_hash = state
    if bundle.get("sourceHashes") != hashes or bundle.get("testbenchHash") != tb_hash:
        raise ValueError("Runner source identity mismatch")
    import re
    checks = re.findall(r"^CHECK (VP-MSHR-\d+) (CP-\d+) (PASS)$", bundle["output"], re.M)
    lines = [line for line in bundle["output"].splitlines() if line.startswith("CHECK ")]
    if len(lines) != len(checks) or checks != directed.EXPECTED or [tuple(c) for c in bundle["checks"]] != checks:
        raise ValueError("Incomplete or ambiguous directed checks")
    if not bundle.get("toolVersion") or not bundle.get("startedAt") or not bundle.get("endedAt"):
        raise ValueError("Missing runner metadata")
    return checks


def run(project):
    project = Path(project).resolve()
    original = (ROOT / "examples/l2_mshr").resolve()
    if project == original or original in project.parents or not (project / "sael.project.yaml").is_file():
        raise ValueError("Use a disposable L2 project copy")
    model = model_loader.load(project)
    if model.config.get("projectId") != "L2-MSHR-EVAL" or model.profile != "default":
        raise ValueError("Expected the default L2 MSHR project")
    if model.fatal or any(d.get("blocking") for d in model.diagnostics):
        raise ValueError("Project has blocking diagnostics")
    record = model.records.get("ART-DIRECTED", {})
    tb_path = "verif/l2_mshr_merge_boundaries_tb.sv"
    if record.get("path") != tb_path or record.get("contentHash") != digest((project / tb_path).read_bytes()):
        raise ValueError("Directed testbench artifact is not registered correctly")
    before = source_state(project)
    inputs = evidence.input_digests(model)
    command = [sys.executable, "-B", str(ROOT / "tests/run_l2_mshr_directed.py")]
    completed = subprocess.run(command, check=True, capture_output=True, text=True, encoding="utf8", timeout=600)
    bundle = json.loads(completed.stdout)
    checks = validate_bundle(bundle, before)
    if source_state(project) != before:
        raise ValueError("Project sources changed during execution")
    current = model_loader.load(project)
    if evidence.input_digests(current) != inputs or current.fatal:
        raise ValueError("Project inputs changed during execution")

    token = uuid4().hex.upper()
    created = []

    def create(path, data):
        with path.open("xb") as output:
            created.append(path)
            output.write(data)

    def artifact(aid, relative, data):
        create(project / relative, data)
        record = dict(schemaVersion=1, kind="Artifact", id=aid, title=relative, revision=1,
                      lifecycle="draft", owner="evaluation", artifactKind="log", path=relative,
                      contentHash=digest(data), profiles=["default"])
        create(project / ".sael/artifacts" / (aid + ".json"), json.dumps(record).encode())

    try:
        log_id, command_id = "ART-LOG-" + token, "ART-CMD-" + token
        artifact(log_id, f"verif/directed-{token}.log", bundle["output"].encode("utf8"))
        command_bytes = json.dumps([command], separators=(",", ":")).encode()
        artifact(command_id, f"verif/command-{token}.json", command_bytes)
        if evidence.input_digests(model_loader.load(project)) != inputs:
            raise ValueError("Project inputs changed before publication")
        run_record = dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + token,
                          runId="l2-" + token, revision=1, title="L2 directed merge checks",
                          owner="evaluation", lifecycle="draft", profileId="default",
                          tool=dict(name="Verilator", version=bundle["toolVersion"]), seed=0,
                          startedAt=bundle["startedAt"], endedAt=bundle["endedAt"], provenance="real",
                          artifacts=[log_id, command_id], commandArtifactId=command_id,
                          inputs=dict(inputs, commandDigest=digest(command_bytes)),
                          results=[dict(patternId=vp, checkpointId=cp, artifactId=log_id,
                                        reason="Directed RTL check passed", status="pass")
                                   for vp, cp, _ in checks])
        with TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "run.json"
            manifest.write_text(json.dumps(run_record), encoding="utf8")
            return evidence.import_manifest(model_loader.load(project), manifest, False)
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().project), ensure_ascii=False))
