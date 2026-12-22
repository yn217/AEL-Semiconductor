"""Run a read-only Workbench with an opt-in in-app browser probe."""
import argparse
from hashlib import sha256
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from acceptance_audit import evidence_fingerprint


class ProbeHandler(serve.Handler):
    def send_header(self, keyword, value):
        if (keyword == "Content-Security-Policy" and "layoutChild" in urlsplit(self.path).query):
            value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        return super().send_header(keyword, value)

    def respond(self):
        path = urlsplit(self.path).path
        if path == "/app/bootstrap.js":
            bootstrap = (ROOT / "viewer/app/bootstrap.js").read_bytes()
            bootstrap += b"\nif(new URLSearchParams(location.search).has('sourceActionProbe')) import('/__source_action_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('routingProbe')) import('/__routing_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('cellProbe')) import('/__cell_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('narrowTraceProbe')) import('/__narrow_trace_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('multiProbe')) import('/__multi_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('overviewProbe')) import('/__overview_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('minimapProbe')) import('/__minimap_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('longLineProbe')) import('/__long_line_probe.mjs');\n"
            bootstrap += b"\nif(new URLSearchParams(location.search).has('tableReportProbe')) import('/__table_report_probe.mjs');\n"
            return self.send(bootstrap + b"\nconst probeParams=new URLSearchParams(location.search); if(probeParams.has('routingProbe')) {} else if(probeParams.has('historyProbe')) import('/__history_probe.mjs?run='+Date.now()); else if(probeParams.has('conflictProbe')) import('/__conflict_probe.mjs?run='+Date.now()); else if(probeParams.has('raceProbe')) import('/__race_probe.mjs?run='+Date.now()); else if(probeParams.has('layoutChild')) {} else if(probeParams.has('missingObservationProbe')) import('/__missing_observation_probe.mjs?run='+Date.now()); else if(probeParams.has('compareProbe')) import('/__compare_probe.mjs?run='+Date.now()); else if(probeParams.has('relocationProbe')) import('/__relocation_probe.mjs?run='+Date.now()); else if(probeParams.has('linkProbe')) import('/__link_probe.mjs?run='+Date.now()); else if(probeParams.has('gapProbe')) import('/__gap_probe.mjs?run='+Date.now()); else if(probeParams.has('restartProbe')) import('/__restart_probe.mjs?run='+Date.now()); else if(probeParams.has('waveProbe')) import('/__wave_probe.mjs?run='+Date.now()); else if(probeParams.has('resumeProbe')) import('/__resume_probe.mjs?run='+Date.now()); else if(!probeParams.has('tableReportProbe')&&!probeParams.has('manualKeyboard')&&!probeParams.has('cellProbe')&&!probeParams.has('narrowTraceProbe')) import('/__probe.mjs?run='+Date.now());\n", mime="text/javascript")
        if path == "/__source_action_probe.mjs":
            return self.send((ROOT / "tests/inapp_source_action_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__table_report_probe.mjs":
            return self.send((ROOT / "tests/inapp_table_report_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__long_line_probe.mjs":
            return self.send((ROOT / "tests/inapp_long_line_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__routing_probe.mjs":
            return self.send((ROOT / "tests/inapp_routing_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__narrow_trace_probe.mjs":
            return self.send((ROOT / "tests/inapp_narrow_trace_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__cell_probe.mjs":
            return self.send((ROOT / "tests/inapp_cell_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__history_probe.mjs":
            return self.send((ROOT / "tests/inapp_history_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__conflict_probe.mjs":
            return self.send((ROOT / "tests/inapp_conflict_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__race_probe.mjs":
            return self.send((ROOT / "tests/inapp_race_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__link_probe.mjs":
            return self.send((ROOT / "tests/inapp_link_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__missing_observation_probe.mjs":
            return self.send((ROOT / "tests/inapp_missing_observation_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__compare_probe.mjs":
            return self.send((ROOT / "tests/inapp_compare_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__multi_probe.mjs":
            return self.send((ROOT / "tests/inapp_multi_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__overview_probe.mjs":
            return self.send((ROOT / "tests/inapp_overview_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__minimap_probe.mjs":
            return self.send((ROOT / "tests/inapp_minimap_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__relocation_probe.mjs":
            return self.send((ROOT / "tests/inapp_relocation_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__gap_probe.mjs":
            return self.send((ROOT / "tests/inapp_gap_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__restart_probe.mjs":
            return self.send((ROOT / "tests/inapp_restart_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/api/status" and self.server.simulated_restart:
            return self.send(serve.encode(dict(snapshotId=self.state.versions[0].snapshot_id,
                instanceId="simulated-new-instance", indexing=False, problem=False)))
        if path == "/__wave_probe.mjs":
            return self.send((ROOT / "tests/inapp_wave_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__resume_probe.mjs":
            return self.send((ROOT / "tests/inapp_resume_probe.mjs").read_bytes(), mime="text/javascript")
        if path == "/__probe.mjs":
            return self.send((ROOT / "tests/inapp_workbench_probe.mjs").read_bytes(),
                             mime="text/javascript")
        return super().respond()

    def do_POST(self):
        if self.server.relocation_sandbox and self.path == "/api/v1/artifact-refresh":
            return super().do_POST()
        if self.path == "/__probe/gap-fix" and self.server.gap_sandbox:
            if not self.authorize(write=True) or self.headers.get("X-SAEL-Confirm") != "yes":
                return
            preview = self.server.project / "analysis/interaction-preview.json"
            data = json.loads(preview.read_text(encoding="utf8"))
            data["cases"][0]["expectations"][0]["value"] = self.server.gap_original_value
            preview.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
            return self.send(b'{"fixed":true}')
        if self.path in ("/api/v1/ai-answer-preview", "/api/v1/ai-question-preview"):
            return super().do_POST()  # Validation only, no writes or provider calls.
        if self.server.routing_sandbox and self.path == "/api/v1/tasks/rtl/plan-jobs":
            return super().do_POST()  # Local planning only, no provider execution.
        if self.path == "/__probe/restart" and self.server.restart_sandbox:
            if self.authorize(write=True):
                self.server.simulated_restart = True
                self.send(b'{"simulated":true}')
            return
        if self.server.review_sandbox and self.path in ("/api/v1/reviews", "/api/v1/gap-drafts", "/api/v1/gap-review", "/api/v1/gap-draft-bundle"):
            return super().do_POST()
        if self.server.evidence_sandbox and self.path == "/api/v1/source-pin":
            return super().do_POST()
        if self.path != "/__probe/result":
            return self.error(403, "Read-only probe server")
        if not self.authorize(write=True):
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError("Invalid probe report size")
            result = json.loads(self.rfile.read(size))
            if (not isinstance(result, dict) or type(result.get("passed")) is not bool
                    or not isinstance(result.get("checks"), list)
                    or len(result["checks"]) > 128):
                raise ValueError("Invalid probe report")
            current_fingerprint = evidence_fingerprint()
            result["sourceFingerprint"] = self.server.source_fingerprint
            result["sourceUnchanged"] = current_fingerprint == self.server.source_fingerprint
            result["passed"] = (result["passed"] and result["sourceUnchanged"]
                                and bool(self.server.state.versions)
                                and result.get("snapshotId") == self.server.state.versions[0].snapshot_id)
            if self.server.report:
                result["receivedAt"] = datetime.now(timezone.utc).isoformat()
                self.server.report.parent.mkdir(parents=True, exist_ok=True)
                self.server.report.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                              encoding="utf8")
            print("INAPP_PROBE " + json.dumps(result, ensure_ascii=True), flush=True)
            self.send(b'{"received":true}')
        except (ValueError, UnicodeError):
            self.error(400, "Invalid probe report")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8892)
    parser.add_argument("--cell-sandbox", action="store_true", help="Add isolated table cell anchors")
    parser.add_argument("--report", type=Path, help="Optional local probe report path")
    parser.add_argument("--relocation-sandbox", action="store_true", help="Pin and edit an isolated specification for relocation review")
    parser.add_argument("--batch-relocation-sandbox", action="store_true", help="Exercise batch relocation in an isolated RTL file")
    parser.add_argument("--rtl-range-sandbox", action="store_true", help="Seed an isolated RTL range result for browser inspection")
    parser.add_argument("--review-sandbox", action="store_true",
                        help="Permit review writes only in a temporary fixture copy")
    parser.add_argument("--gap-sandbox", action="store_true",
                        help="Add a missing expectation to the isolated review fixture")
    parser.add_argument("--missing-observation-sandbox", action="store_true",
                        help="Remove one observation link from an isolated fixture copy")
    parser.add_argument("--impact-sandbox", action="store_true",
                        help="Publish two snapshots of an isolated fixture for impact review")
    parser.add_argument("--long-source-sandbox", action="store_true",
                        help="Extend an isolated specification for source-window resume testing")
    parser.add_argument("--long-rtl-sandbox", action="store_true", help="Extend isolated RTL for minimap navigation")
    parser.add_argument("--long-line-sandbox", action="store_true", help="Add an oversized specification line to an isolated fixture")
    parser.add_argument("--evidence-sandbox", action="store_true", help="Add explicitly synthetic checkpoint evidence in an isolated fixture")
    parser.add_argument("--coverage-sandbox", action="store_true", help="Load recorded FIFO counters in an isolated fixture")
    parser.add_argument("--wave-sandbox", action="store_true",
                        help="Register a synthetic VCD in an isolated fixture")
    parser.add_argument("--routing-sandbox", action="store_true", help="Enable local planning-only provider fixtures")
    parser.add_argument("--timing-sandbox", action="store_true",
                        help="Register a synthetic timing chart in an isolated fixture")
    parser.add_argument("--restart-sandbox", action="store_true",
                        help="Simulate a new Core instance in status responses")
    parser.add_argument("--windowed-sandbox", action="store_true",
                        help="Exercise server-side catalog and source range paging on the fixture")
    parser.add_argument("--navigation-sandbox", action="store_true",
                        help="Add isolated synthetic requirements for navigation race testing")
    parser.add_argument("--definition-sandbox", action="store_true", help="Add isolated cross-file RTL navigation fixtures")
    parser.add_argument("--source-diff-sandbox", action="store_true",
                        help="Create an isolated Git baseline with distant RTL changes")
    args = parser.parse_args()
    if args.windowed_sandbox:
        serve.EAGER_LIMIT = 0
    with TemporaryDirectory(prefix="sael-probe-") as temporary, ThreadingHTTPServer(
            ("127.0.0.1", args.port), ProbeHandler) as server:
        fixture = ROOT / "examples/sync_fifo"
        server.project = (Path(shutil.copytree(fixture, Path(temporary) / "fixture",
            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))) if args.review_sandbox or args.gap_sandbox or args.missing_observation_sandbox or args.impact_sandbox or args.long_source_sandbox or args.long_rtl_sandbox or args.wave_sandbox or args.timing_sandbox or args.coverage_sandbox or args.evidence_sandbox or args.definition_sandbox or args.navigation_sandbox or args.source_diff_sandbox or args.relocation_sandbox or args.rtl_range_sandbox or args.batch_relocation_sandbox else fixture)
        if args.long_line_sandbox and server.project == fixture:
            server.project = Path(shutil.copytree(fixture, Path(temporary) / "long-line-fixture",
                ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__")))
        if args.cell_sandbox and server.project == fixture:
            server.project = Path(shutil.copytree(fixture, Path(temporary) / "cell-fixture",
                ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__")))
        if args.cell_sandbox:
            lines = (server.project / "specs/fifo.md").read_text(encoding="utf8").splitlines()
            line_no = next(i for i, line in enumerate(lines, 1) if line.startswith("|wr_en|input|"))
            for cell, req in (("wr_en", "REQ-FIFO-003-B"), ("input", "REQ-FIFO-003-A")):
                start = lines[line_no - 1].index(cell) + 1
                anchor_id = "ANC-PROBE-CELL-" + cell.upper()
                template = json.loads((server.project / ".sael/anchors/ANC-SPEC-003-B.json").read_text(encoding="utf8"))
                template.update(id=anchor_id, title=anchor_id)
                template["locator"]["textHash"] = sha256(cell.encode()).hexdigest()
                template["snapshot"]["span"] = dict(startLine=line_no, startColumn=start,
                    endLine=line_no, endColumn=start + len(cell))
                (server.project / (".sael/anchors/" + anchor_id + ".json")).write_text(
                    json.dumps(template, indent=2) + "\n", encoding="utf8")
                path = server.project / (".sael/requirements/" + req + ".json")
                record = json.loads(path.read_text(encoding="utf8"))
                record["sourceAnchors"].append(anchor_id)
                path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        if args.missing_observation_sandbox:
            (server.project / ".sael/traces/TR-CP-003-03-CP-04.json").unlink()
        if args.gap_sandbox:
            preview = server.project / "analysis/interaction-preview.json"
            data = json.loads(preview.read_text(encoding="utf8"))
            server.gap_original_value = data["cases"][0]["expectations"][0]["value"]
            data["cases"][0]["expectations"][0]["value"] = None
            preview.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        if args.source_diff_sandbox:
            import subprocess
            source = server.project / "rtl/sync_fifo.sv"
            with source.open("ab") as stream:
                stream.write(b"\n" + b"// baseline padding\n" * 800)
                stream.write(("// " + "界😀" * 5000 + "\n").encode("utf8"))
            def fixture_git(*arguments):
                subprocess.run(["git", "-C", str(server.project), *arguments],
                               check=True, capture_output=True)
            fixture_git("init")
            fixture_git("add", "--", "rtl/sync_fifo.sv")
            fixture_git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                        "commit", "-m", "isolated diff baseline")
            lines = source.read_bytes().splitlines(keepends=True)
            lines[-500] = b"// first changed line\n"
            lines[-100] = b"// second changed line\n"
            lines[-1] = ("// " + "新😀" * 5000 + "\n").encode("utf8")
            source.write_bytes(b"".join(lines))
            artifact = server.project / ".sael/artifacts/ART-RTL.json"
            record = json.loads(artifact.read_text(encoding="utf8"))
            record["contentHash"] = sha256(source.read_bytes()).hexdigest()
            artifact.write_text(json.dumps(record, indent=2) + "\n", encoding="utf8")
        if args.navigation_sandbox:
            template = json.loads((server.project / ".sael/requirements/REQ-FIFO-003-A.json").read_text(encoding="utf8"))
            template["parent"] = None
            for i in range(40):
                rid = f"REQ-PROBE-{i:03}"
                item = dict(template, id=rid, title=f"Synthetic navigation {i}")
                (server.project / (".sael/requirements/" + rid + ".json")).write_text(
                    json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        if args.definition_sandbox:
            from project_init import record, encode
            config_path = server.project / "sael.project.yaml"
            config = json.loads(config_path.read_text(encoding="utf8"))
            for rid, filename, content in (
                    ("ART-PROBE-TOP", "rtl/probe_top.sv", "module probe_top;\n  probe_leaf u_leaf();\nendmodule\n"),
                    ("ART-PROBE-LEAF", "rtl/probe_leaf.sv", "module probe_leaf;\nendmodule\n")):
                raw = content.encode("utf8")
                (server.project / filename).write_bytes(raw)
                artifact = record("Artifact", rid, artifactKind="rtl", path=filename, profiles=["default"],
                                  contentHash=sha256(raw).hexdigest())
                (server.project / (".sael/artifacts/" + rid + ".json")).write_bytes(encode(artifact))
                config["profiles"][0]["orderedSources"].append(filename)
            config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf8")
        if args.evidence_sandbox:
            import evidence
            import model_loader
            from project_init import record, encode
            source = server.project / 'verif/probe-result.log'
            source.write_text('DEMO only\nCP-01 synthetic failure\n', encoding='utf8')
            artifact = record('Artifact', 'ART-PROBE-LOG', artifactKind='log', path='verif/probe-result.log',
                              profiles=['default'], contentHash=sha256(source.read_bytes()).hexdigest())
            (server.project / '.sael/artifacts/ART-PROBE-LOG.json').write_bytes(encode(artifact))
            model = model_loader.load(server.project)
            run = dict(schemaVersion=1, kind='EvidenceRun', id='EV-PROBE', title='Synthetic probe', revision=1,
                lifecycle='draft', owner='fixture', profileId='default', runId='probe-demo',
                tool=dict(name='fixture', version='1.0'), seed=1, startedAt='2026-01-01T00:00:00Z',
                endedAt='2026-01-01T00:01:00Z', provenance='synthetic', artifacts=['ART-PROBE-LOG'],
                inputs=dict(evidence.input_digests(model), commandDigest='0'*64),
                results=[dict(patternId='VP-FIFO-003-01', checkpointId='CP-01', status='fail',
                    artifactId='ART-PROBE-LOG', reason='Synthetic probe only',
                    span=dict(startLine=2, startColumn=1, endLine=2, endColumn=6))])
            folder = server.project / '.sael/evidence'
            folder.mkdir(exist_ok=True)
            (folder / 'EV-PROBE.json').write_bytes(encode(run))
        if args.coverage_sandbox:
            from project_init import record, encode
            source = server.project / 'verif/fifo_sva_coverage.json'
            shutil.copyfile(ROOT / 'evidence/core/fifo-sva-coverage.json', source)
            artifact = record('Artifact', 'ART-PROBE-COVERAGE', artifactKind='coverage',
                              path='verif/fifo_sva_coverage.json', profiles=['default'],
                              contentHash=sha256(source.read_bytes()).hexdigest())
            (server.project / '.sael/artifacts/ART-PROBE-COVERAGE.json').write_bytes(encode(artifact))
        if args.timing_sandbox:
            from project_init import record, encode
            source = server.project / "verif/probe.tcd.json"
            source.write_text(json.dumps(dict(formatVersion=2, signals=[
                dict(id="req", name="req", type="binary", values=[dict(start=0, value=0), dict(start=4, value=1)]),
                dict(id="clk", name="clk", type="clock", generator=dict(start=0, period=2, duty=.5,
                    phase=0, initial=0, polarity="positive")),
                dict(id="dense", name="dense", type="logic", values=[
                    dict(start=i, value=("x" if i == 2500 else "z" if i == 2501 else str(i % 2)))
                    for i in range(6001)])]), indent=2) + "\n", encoding="utf8")
            artifact = record("Artifact", "ART-PROBE-TIMING", artifactKind="timing",
                              path="verif/probe.tcd.json", profiles=["default"],
                              contentHash=sha256(source.read_bytes()).hexdigest())
            (server.project / ".sael/artifacts/ART-PROBE-TIMING.json").write_bytes(encode(artifact))
        if args.wave_sandbox:
            from project_init import record, encode
            source = server.project / "verif/probe.vcd"
            source.write_text("$timescale 1 ns $end\n$scope module top $end\n"
                                "$var wire 1 ! rd_accept $end\n$var wire 4 @ data_bus [3:0] $end\n"
                                "$upscope $end\n$enddefinitions $end\n"
                                "#0\n0!\nb1111 @\n#5\n1!\n#10\n0!\nbx1 @\n", encoding="ascii")
            artifact = record("Artifact", "ART-PROBE-WAVE", artifactKind="log",
                              path="verif/probe.vcd", profiles=["default"],
                              contentHash=sha256(source.read_bytes()).hexdigest())
            (server.project / ".sael/ART-PROBE-WAVE.json").write_bytes(encode(artifact))
        if args.long_rtl_sandbox:
            source = server.project / 'rtl/sync_fifo.sv'
            with source.open('a', encoding='utf8') as stream:
                stream.write(''.join(f'\n// Synthetic RTL line {i}\n' for i in range(2000)))
            artifact = server.project / '.sael/artifacts/ART-RTL.json'
            record = json.loads(artifact.read_text(encoding='utf8'))
            record['contentHash'] = sha256(source.read_bytes()).hexdigest()
            artifact.write_text(json.dumps(record, indent=2) + '\n', encoding='utf8')
            # The synthetic suffix leaves the existing source ranges unchanged.
            # Bind the isolated fixture's anchors to this new source version.
            for anchor_path in (server.project / '.sael/anchors').glob('*.json'):
                anchor = json.loads(anchor_path.read_text(encoding='utf8'))
                if anchor.get('artifact') == 'ART-RTL':
                    anchor['snapshot']['contentHash'] = record['contentHash']
                    anchor_path.write_text(json.dumps(anchor, indent=2) + '\n', encoding='utf8')
        if args.long_line_sandbox:
            source = server.project / 'specs/fifo.md'
            with source.open('ab') as stream:
                stream.write(b'\n\n' + b'x' * (1024 * 1024 + 1) + b'\n\nAfter oversized line.\n')
            artifact = server.project / '.sael/artifacts/ART-SPEC.json'
            record = json.loads(artifact.read_text(encoding='utf8'))
            record['contentHash'] = sha256(source.read_bytes()).hexdigest()
            artifact.write_text(json.dumps(record, indent=2) + '\n', encoding='utf8')
            for anchor_path in (server.project / '.sael/anchors').glob('*.json'):
                anchor = json.loads(anchor_path.read_text(encoding='utf8'))
                if anchor.get('artifact') == 'ART-SPEC':
                    anchor['snapshot']['contentHash'] = record['contentHash']
                    anchor_path.write_text(json.dumps(anchor, indent=2) + '\n', encoding='utf8')
        if args.long_source_sandbox:
            source = server.project / 'specs/fifo.md'
            with source.open('a', encoding='utf8') as stream:
                stream.write(''.join(f'\nSynthetic source line {i}\n' for i in range(2000)))
            artifact = server.project / '.sael/artifacts/ART-SPEC.json'
            record = json.loads(artifact.read_text(encoding='utf8'))
            record['contentHash'] = sha256(source.read_bytes()).hexdigest()
            artifact.write_text(json.dumps(record, indent=2) + '\n', encoding='utf8')
        server.profile = None
        server.report = args.report
        server.review_sandbox = args.review_sandbox or args.gap_sandbox
        server.relocation_sandbox = args.relocation_sandbox
        server.gap_sandbox = args.gap_sandbox
        server.evidence_sandbox = args.evidence_sandbox
        server.restart_sandbox = args.restart_sandbox
        server.simulated_restart = False
        server.source_fingerprint = evidence_fingerprint()
        server.routing_sandbox = args.routing_sandbox
        if args.routing_sandbox:
            from task_router import ProviderSpec
            server.task_providers = tuple(ProviderSpec(name, name, frozenset({"propose_rtl_links"}),
                2 * 1024 * 1024, frozenset({"internal"}), is_local=True) for name in ("ASTRA", "MODEL-B"))
        server.state = serve.State(server)
        server.state.refresh()
        if args.rtl_range_sandbox:
            from task_router import ContextSlice, TaskRequest, TaskRouter, ProviderSpec
            model = server.state.versions[0]
            refs = tuple(ContextSlice('ART-RTL', f'RANGE-{i}', i * 100, (i + 1) * 100, 'a' * 64)
                         for i in range(123))
            task = TaskRequest('TASK-RANGE-PROBE', 'propose_rtl_links', model.config['projectId'],
                               model.snapshot_id, model.profile, refs)
            provider = ProviderSpec('ASTRA', 'Synthetic', frozenset({task.kind}), 16384,
                                    frozenset({'internal'}), is_local=True)
            plan = TaskRouter(envelope_reserve=0).plan(task, [provider])
            server.state.task_jobs['JOB-RANGE-PROBE'] = dict(jobId='JOB-RANGE-PROBE', taskId=task.task_id,
                snapshotId=model.snapshot_id, profileId=model.profile, state='completed', completedUnits=0,
                totalUnits=len(plan.assignments), message='Synthetic range probe', diagnostics=[],
                data=dict(status='incomplete_search', proposals=[]), _task=task, _plan=plan,
                _finishedAssignments=set(), _unprocessedRefs=refs)
        if args.relocation_sandbox:
            original = server.state.versions[0].sources["ART-SPEC"]
            server.state.archive.pin("ART-SPEC", original)
            server.state.archive.pin("ART-RTL", server.state.versions[0].sources["ART-RTL"])
            source = server.project / "specs/fifo.md"
            source.write_bytes(b"<!-- relocation probe -->\n" + source.read_bytes())
            rtl = server.project / "rtl/sync_fifo.sv"
            rtl.write_bytes(b"// relocation probe\n" + rtl.read_bytes())
            server.state.refresh(verify=True)
        if args.batch_relocation_sandbox:
            server.state.archive.pin("ART-RTL", server.state.versions[0].sources["ART-RTL"])
            rtl = server.project / "rtl/sync_fifo.sv"
            rtl.write_bytes(b"// isolated batch probe\n" + rtl.read_bytes() + b"\n/*" + b"x" * 1048576 + b"*/\n")
            server.state.refresh(verify=True)
        if args.impact_sandbox:
            source = server.project / "verif/fifo_sva.sv"
            source.write_text(source.read_text("utf8") + "\n// isolated impact probe\n", encoding="utf8")
            server.state.refresh(verify=True)
        suffix = "?coverageProbe=1" if args.coverage_sandbox else "?restartProbe=1" if args.restart_sandbox else "?waveProbe=1" if args.wave_sandbox else "?impactProbe=1" if args.impact_sandbox else "?reviewProbe=1" if args.review_sandbox else ""
        print(f"PROBE_URL http://127.0.0.1:{server.server_port}/{suffix}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
