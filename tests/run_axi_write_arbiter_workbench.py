"""Run the AXI evaluation bench and import versioned evidence into a project copy.

The project must be a disposable copy of examples/axi_write_arbiter. Generated
files are created exclusively. No source or existing evidence is overwritten.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/oracles"))
import evidence
import model_loader
import test_axi_write_arbiter_rtl_oracle as bench


def digest(data):
    return sha256(data).hexdigest()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def checkpoint_results(text, artifact_id):
    """Only report checkpoints for conditions actually observed in the trace."""
    edges = bench.parse_trace(text)
    oracle = bench.awa.Oracle()
    early_cycles, reset_phases = set(), set()
    for cycle, edge in enumerate(edges):
        # Observe the independent ledger before this edge changes its phase.
        if edge["rst_n"] and oracle.phase == "AW" and oracle.owner is not None:
            if edge["s_wvalid"][oracle.owner]:
                early_cycles.add(cycle)
        if not edge["rst_n"] and oracle.phase in {"AW", "W", "B"}:
            reset_phases.add(oracle.phase)
        oracle.step(cycle, edge)
    if not edges or "END" not in text or oracle.violations:
        raise ValueError("Incomplete trace or environment violation")
    # Each key is a specification pattern, its oracle check, and the
    # observation that makes that check relevant to the pattern.
    cases = {
        "VP-AWA-01": ("aw-grant-round-robin", lambda e, p: all(e["s_awvalid"])),
        "VP-AWA-02": ("aw-held-to-target", lambda e, p: e["m_awvalid"] and not e["m_awready"]),
        "VP-AWA-04": ("w-ready-owner-only", lambda e, p: all(e["s_wvalid"]) and e["m_wready"]),
        "VP-AWA-05": ("w-stall-hold", lambda e, p: bool(p and p["m_wvalid"] and
                       p["m_w"]["last"] and not p["m_wready"])),
        "VP-AWA-06": ("b-stall-hold", lambda e, p: bool(p and p["m_bvalid"] and not p["m_bready"])),
        "VP-AWA-07": ("b-routed-to-owner", lambda e, p: e["m_bvalid"] and e["m_bready"]),
    }
    results = []
    for pattern, (check, condition) in cases.items():
        observations = [r for r in oracle.results if r["checkpointId"] == check and
                        condition(edges[r["cycle"]], edges[r["cycle"] - 1] if r["cycle"] else None)]
        if observations:
            failed = [r["cycle"] for r in observations if r["status"] == "fail"]
            results.append(dict(patternId=pattern, checkpointId="CP-01", artifactId=artifact_id,
                                status="fail" if failed else "pass",
                                reason=f"{check}: {len(observations)} observations, failed cycles {failed}"))
    # Early W must be presented by the owner before target AW acceptance.
    # Reset coverage requires actual interruption of all three active phases.
    if early_cycles:
        results.append(dict(patternId="VP-AWA-03", checkpointId="CP-01", artifactId=artifact_id,
                            status="pass", reason=f"no-w-before-target-aw: {len(early_cycles)} early W edges"))
    if reset_phases == {"AW", "W", "B"}:
        results.append(dict(patternId="VP-AWA-08", checkpointId="CP-01", artifactId=artifact_id,
                            status="pass", reason="reset-handshakes-held-off: interrupted AW, W and B"))
    # Never publish partial PASS results when another oracle check failed.
    if any(r["status"] == "fail" for r in oracle.results):
        raise ValueError("Oracle reported a failure; inspect the simulator trace")
    if not results:
        raise ValueError("No relevant checkpoints were exercised")
    return results


def scenario_results(simulations, artifact_id):
    """Validate each simulator invocation independently before merging checkpoints."""
    grouped = {}
    if not simulations:
        raise ValueError("No simulations")
    for command, output in simulations:
        if sum(line.strip() == "END" for line in output.splitlines()) != 1:
            raise ValueError("Incomplete or ambiguous scenario trace")
        for result in checkpoint_results(output, artifact_id):
            key = result["patternId"], result["checkpointId"]
            grouped.setdefault(key, []).append((command, result))
    results = []
    for key in sorted(grouped):
        observations = grouped[key]
        result = dict(observations[0][1])
        result["status"] = "fail" if any(r["status"] == "fail" for _, r in observations) else "pass"
        result["reason"] = "; ".join(" ".join(command[1:]) + ": " + r["reason"]
                                     for command, r in observations)
        results.append(result)
    return results


def run(project):
    project = Path(project).resolve()
    original = (ROOT / "examples/axi_write_arbiter").resolve()
    if project == original or original in project.parents or not (project / "sael.project.yaml").is_file():
        raise ValueError("Use a disposable AXI project copy")
    token = uuid4().hex.upper()
    created = []

    def create(path, data):
        with path.open("xb") as output:
            created.append(path)
            output.write(data)

    def artifact_record(aid, relative, data, kind):
        record = dict(schemaVersion=1, kind="Artifact", id=aid, title=relative, revision=1,
                      lifecycle="draft", owner="evaluation", artifactKind=kind, path=relative,
                      contentHash=digest(data), profiles=["default"])
        create(project / ".sael/artifacts" / (aid + ".json"), json.dumps(record).encode())

    def artifact(aid, relative, data, kind):
        create(project / relative, data)
        artifact_record(aid, relative, data, kind)

    def input_artifact(aid, relative, source, kind):
        data = source.read_bytes()
        record_path = project / ".sael/artifacts" / (aid + ".json")
        if record_path.exists() or (project / relative).exists():
            if not record_path.is_file() or not (project / relative).is_file():
                raise ValueError("Conflicting input artifact: " + aid)
            record = json.loads(record_path.read_text("utf8"))
            if (record.get("path") != relative or record.get("artifactKind") != kind or
                    record.get("contentHash") != digest(data) or (project / relative).read_bytes() != data):
                raise ValueError("Changed input artifact: " + aid)
        else:
            artifact(aid, relative, data, kind)

    try:
        # The bench and additional SVA are registered as inputs before hashing.
        bench_path = "verif/axi_write_arbiter_trace_tb.sv"
        sva_path = "verif/axi_write_arbiter_response_sva.sv"
        input_artifact("ART-TRACE-TB", bench_path, bench.TB, "test")
        input_artifact("ART-RESPONSE-SVA", sva_path, bench.B_SVA, "sva")
        oracle_path = "verif/axi_write_arbiter_oracle.py"
        oracle_source = project / oracle_path
        if oracle_source.read_text("utf8") != (ROOT / "examples/axi_write_arbiter" / oracle_path).read_text("utf8"):
            raise ValueError("Project oracle differs from the oracle used by the runner")
        oracle_record = project / ".sael/artifacts/ART-ORACLE-PY.json"
        if oracle_record.exists():
            record = json.loads(oracle_record.read_text("utf8"))
            if record.get("path") != oracle_path or record.get("contentHash") != digest(oracle_source.read_bytes()):
                raise ValueError("Changed oracle artifact")
        else:
            artifact_record("ART-ORACLE-PY", oracle_path, oracle_source.read_bytes(), "test")
        model = model_loader.load(project)
        if model.config.get("projectId") != "EVAL-AXI-WRITE-ARBITER":
            raise ValueError("Expected an AXI write arbiter project")
        inputs = evidence.input_digests(model)
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            build = ["verilator", "--binary", "--timing", "--assert", "--top-module", bench.TOP,
                     "--Mdir", str(work / "obj_dir"), "-o", "sim",
                     str(project / "rtl/axi_write_arbiter.sv"),
                     str(project / "verif/axi_write_arbiter_sva.sv"),
                     str(project / sva_path), str(project / bench_path)]
            version = subprocess.check_output(["verilator", "--version"], text=True).strip()
            started = now()
            subprocess.run(build, check=True, capture_output=True, text=True, timeout=300)
            simulations = []
            for scenario in ("both", "stall", "early", "wlast", "bstall", "reset"):
                command = [str(work / "obj_dir/sim"), "+SCN=" + scenario, "+SEED=1"]
                simulation = subprocess.run(command, check=True, capture_output=True, text=True, timeout=300)
                simulations.append((command, simulation.stdout + simulation.stderr))
            ended = now()
        log = "\n".join(text for _, text in simulations)
        log_id = "ART-LOG-" + token
        results = scenario_results(simulations, log_id)
        required = {"VP-AWA-01", "VP-AWA-02", "VP-AWA-03", "VP-AWA-04", "VP-AWA-05", "VP-AWA-06", "VP-AWA-07", "VP-AWA-08"}
        if {result["patternId"] for result in results} != required:
            raise ValueError("The FX-03/04 scenarios did not exercise every required checkpoint")
        artifact(log_id, f"verif/trace-{token}.log", log.encode(), "log")
        commands = [build] + [command for command, _ in simulations]
        cmd_id = "ART-CMD-" + token
        artifact(cmd_id, f"verif/commands-{token}.json",
                 json.dumps(commands, separators=(",", ":")).encode(), "log")
        if evidence.input_digests(model_loader.load(project)) != inputs:
            raise ValueError("Project inputs changed during simulation")
        run_record = dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + token,
                          runId="awa-" + token, revision=1, title="AXI RTL arbitration and stall simulation",
                          owner="evaluation", lifecycle="draft", profileId="default",
                          tool=dict(name="Verilator", version=version), seed=1,
                          startedAt=started, endedAt=ended, provenance="real",
                          artifacts=[log_id, cmd_id], commandArtifactId=cmd_id, results=results,
                          inputs=dict(inputs, commandDigest=digest(json.dumps(
                              commands, separators=(",", ":")).encode())))
        with tempfile.TemporaryDirectory() as work:
            manifest = Path(work) / "run.json"
            manifest.write_text(json.dumps(run_record), encoding="utf8")
            return evidence.import_manifest(model_loader.load(project), manifest, False)
    except Exception:
        # Only remove files created by this invocation if publication failed.
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    print(json.dumps(run(parser.parse_args().project), ensure_ascii=False))
