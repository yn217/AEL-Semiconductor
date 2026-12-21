"""Run the FIFO Verilator scoreboard in a new project copy and import its evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
from fifo_scoreboard_links import register_links

CASES = ("VP-FIFO-001-01", "VP-FIFO-002-01", "VP-FIFO-003-01", "VP-FIFO-003-02",
         "VP-FIFO-003-03", "VP-FIFO-004-01", "VP-FIFO-005-01", "VP-FIFO-005-02",
         "VP-FIFO-006-01", "VP-FIFO-007-01", "VP-FIFO-007-02", "VP-FIFO-008-01")


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def case_log_spans(log_text, cases):
    """Locate unique case-level results in the actual simulator log."""
    wanted = {"CASE_PASS " + case: case for case in cases}
    found = {}
    for line_no, line in enumerate(log_text.splitlines(), 1):
        if line not in wanted:
            continue
        case = wanted[line]
        if case in found:
            raise ValueError("Duplicate case result in log: " + case)
        found[case] = dict(startLine=line_no, startColumn=1, endLine=line_no, endColumn=len(line) + 1)
    if set(found) != set(cases):
        raise ValueError("Missing case result in log")
    return found


def register(project, aid, kind, path):
    record = dict(schemaVersion=1, kind="Artifact", id=aid, title=path, revision=1,
                  lifecycle="draft", owner="fifo-simulation", artifactKind=kind, path=path,
                  contentHash=sha((project / path).read_bytes()), profiles=["default"])
    (project / ".sael/artifacts" / (aid + ".json")).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf8")


def prepare_sva(source, destination, coverage=False):
    """Preserve the source and adapt one array sample for Verilator 5.052."""
    text = source.read_text(encoding="utf8")
    if text.count("    a_mem_hold:") != 1 or text.count("$stable(mem[i])") != 1:
        raise ValueError("SVA changed; review the Verilator memory sampling adapter")
    text = text.replace("    a_mem_hold:",
        "    wire [WIDTH-1:0] cell_value = mem[i];\n"
        "    logic [WIDTH-1:0] previous_cell;\n"
        "    always_ff @(posedge clk) previous_cell <= cell_value;\n"
        "    a_mem_hold:")
    text = text.replace("$stable(mem[i])", "cell_value == previous_cell")
    if coverage:
        antecedents = re.findall(
            r"(a_\w+):\s*assert property\s*\(@\(posedge clk\)\s*([^|;]+?)\s*\|(?:->|=>)", text)
        if len(antecedents) != 14 or len({label for label, _ in antecedents}) != 14:
            raise ValueError("SVA properties changed; review antecedent coverage")
        covers = "".join(f"  c_sael_{label}: cover property (@(posedge clk) ({expr}));\n"
                         for label, expr in antecedents)
        if text.count("endmodule") != 1:
            raise ValueError("Unexpected SVA module structure")
        text = text.replace("endmodule", covers + "endmodule")
    destination.write_text(text, encoding="utf8")


def coverage_counts(path):
    """Read Verilator user-cover counters, keyed by generated cover label."""
    source = (ROOT / "examples/sync_fifo/verif/fifo_sva.sv").read_text(encoding="utf8")
    expected = set(re.findall(r"(a_\w+):\s*assert property", source))
    if len(expected) != 14:
        raise ValueError("SVA changed; review expected coverage counters")
    counts = {}
    for line in path.read_text(encoding="utf8").splitlines():
        if "c_sael_" not in line:
            continue
        match = re.fullmatch(r"C '[^']*c_sael_(a_\w+)'\s+(\d+)\s*", line)
        if not match or match[1] not in expected or match[1] in counts:
            raise ValueError("Invalid, unknown or duplicate SVA coverage counter")
        counts[match[1]] = int(match[2])
    if counts.keys() != expected:
        raise ValueError("Missing SVA antecedent counters: " + ", ".join(sorted(expected - counts.keys())))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the copied project and evidence")
    parser.add_argument("--verilator", default="verilator")
    parser.add_argument("--make", default="make")
    parser.add_argument("--make-arg", action="append", default=[], help="Additional make argument")
    parser.add_argument("--sva", action="store_true", help="Enable assertions with the Verilator 5 adapter")
    parser.add_argument("--coverage", action="store_true", help="Enable SVA and record antecedent coverage")
    args = parser.parse_args()
    args.sva = args.sva or args.coverage
    project = args.output.resolve()
    if project.exists():
        parser.error("Output must not exist")
    shutil.copytree(ROOT / "examples/sync_fifo", project,
                    ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))
    if ((ROOT / "tests/rtl/fifo_verilator.cpp").read_bytes()
            != (project / "verif/fifo_verilator.cpp").read_bytes()):
        raise ValueError("Fixture scoreboard differs from the tested source; review both copies")
    sva = None
    if args.sva:
        sva = project / "verif/fifo_sva_verilator.sv"
        prepare_sva(project / "verif/fifo_sva.sv", sva, args.coverage)
        register(project, "ART-FIFO-SVA-ADAPTER", "test", "verif/fifo_sva_verilator.sv")
    initial = model_loader.load(project)
    expected = json.loads((ROOT / "tests/rtl/fifo_case_digests.json").read_text(encoding="utf8"))
    for pid in CASES:
        pattern = initial.records[pid]
        actual = model_loader.digest({key: pattern[key] for key in ("preconditions", "stimulus", "expected")})
        if actual != expected[pid]:
            raise ValueError("Pattern changed; review the scoreboard mapping before running: " + pid)
    register_links(project, [initial.records[pid] for pid in CASES], reproduce=True)
    linked = model_loader.load(project)
    if linked.fatal:
        raise ValueError("Generated scoreboard links failed project validation")
    rtl = project / "rtl/sync_fifo.sv"
    bench = project / "verif/fifo_verilator.cpp"
    log = []
    commands = []
    started = now()

    def run(command, env=None):
        command = [str(x) for x in command]
        commands.append(command)
        log.append("$ " + json.dumps(command))
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace", timeout=300, check=False, env=env)
        log.append(proc.stdout)
        if proc.returncode:
            raise RuntimeError(f"Command failed with exit code {proc.returncode}")
        return proc.stdout

    try:
        version = run([args.verilator, "--version"]).strip()
        with tempfile.TemporaryDirectory(prefix="sael-fifo-") as tmp:
            obj = Path(tmp) / "obj"
            compile_command = [args.verilator, "--cc", "--exe", "--public-flat-rw", "--Mdir", obj,
                               "--top-module", "sync_fifo"]
            if sva:
                compile_command.extend(["--assert", rtl, sva, bench])
            else:
                compile_command.extend([rtl, bench])
            if args.coverage:
                compile_command.append("--coverage-user")
            run(compile_command)
            run([args.make, "-C", obj, "-f", "Vsync_fifo.mk", *args.make_arg])
            coverage_path = project / "verif/fifo_sva_coverage.dat"
            env = dict(os.environ, SAEL_COVERAGE_FILE=str(coverage_path)) if args.coverage else None
            output = run([obj / "Vsync_fifo"], env)
        passed = [line.removeprefix("CASE_PASS ") for line in output.splitlines()
                  if line.startswith("CASE_PASS ")]
        if passed != list(CASES):
            raise RuntimeError("Simulator did not report the expected cases in order")
        log_path = project / "verif/fifo_simulation.log"
        log_text = "\n".join(log)
        spans = case_log_spans(log_text, CASES)
        log_path.write_text(log_text, encoding="utf8")
        register(project, "ART-FIFO-SIM-LOG", "log", "verif/fifo_simulation.log")
        command_bytes = json.dumps(commands, separators=(",", ":")).encode()
        (project / "verif/fifo_commands.json").write_bytes(command_bytes)
        register(project, "ART-FIFO-COMMANDS", "log", "verif/fifo_commands.json")
        artifacts = ["ART-FIFO-SIM-LOG", "ART-FIFO-COMMANDS"]
        if args.coverage:
            counts = coverage_counts(coverage_path)
            register(project, "ART-FIFO-SVA-RAW-COVERAGE", "log", "verif/fifo_sva_coverage.dat")
            report = project / "verif/fifo_sva_coverage.json"
            report.write_text(json.dumps(dict(metric="posedge_antecedent_hits", counts=counts,
                                         unreached=[name for name, count in counts.items() if count == 0],
                                         rawArtifactId="ART-FIFO-SVA-RAW-COVERAGE",
                                         rawSha256=sha(coverage_path.read_bytes())),
                                         indent=2) + "\n", encoding="utf8")
            register(project, "ART-FIFO-SVA-COVERAGE", "coverage", "verif/fifo_sva_coverage.json")
            artifacts.extend(["ART-FIFO-SVA-RAW-COVERAGE", "ART-FIFO-SVA-COVERAGE"])
        model = model_loader.load(project)
        results = []
        for pid in CASES:
            pattern = model.records[pid]
            for cp in pattern["expected"]:
                results.append(dict(patternId=pid, checkpointId=cp["id"], status="pass",
                                    artifactId="ART-FIFO-SIM-LOG",
                                    span=spans[pid],
                                    reason=("Cycle scoreboard and physical memory checks passed for " + pid +
                                            ("; adapted SVA enabled" if sva else "") +
                                            "; log location identifies the case result")))
        command_digest = sha(command_bytes)
        run_id = "fifo-verilator-" + started.replace(":", "").replace("+", "_")
        manifest = dict(schemaVersion=1, kind="EvidenceRun", id="EV-FIFO-VERILATOR",
                        runId=run_id, title="FIFO Verilator scoreboard", revision=1,
                        lifecycle="draft", owner="fifo-simulation", profileId=model.profile,
                        tool=dict(name="Verilator", version=version), seed=None,
                        startedAt=started, endedAt=now(), provenance="real",
                        inputs=dict(evidence.input_digests(model), commandDigest=command_digest),
                        artifacts=artifacts, commandArtifactId="ART-FIFO-COMMANDS", results=results)
        manifest_path = project / "verif/fifo_evidence.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
        result = evidence.import_manifest(model, manifest_path, False, command_artifact="ART-FIFO-COMMANDS")
        print(json.dumps(dict(project=str(project), checkpoints=len(results), evidence=result), indent=2))
    except Exception:
        (project / "verif/fifo_simulation_failure.log").write_text("\n".join(log), encoding="utf8")
        raise


if __name__ == "__main__":
    main()
