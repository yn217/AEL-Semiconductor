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
    def respond(self):
        path = urlsplit(self.path).path
        if path == "/bootstrap.js":
            bootstrap = (ROOT / "viewer/bootstrap.js").read_bytes()
            return self.send(bootstrap + b"\nconst probeParams=new URLSearchParams(location.search); if(probeParams.has('restartProbe')) import('/__restart_probe.mjs?run='+Date.now()); else if(probeParams.has('waveProbe')) import('/__wave_probe.mjs?run='+Date.now()); else if(probeParams.has('resumeProbe')) import('/__resume_probe.mjs?run='+Date.now()); else import('/__probe.mjs?run='+Date.now());\n", mime="text/javascript")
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
        if self.path == "/__probe/restart" and self.server.restart_sandbox:
            if self.authorize(write=True):
                self.server.simulated_restart = True
                self.send(b'{"simulated":true}')
            return
        if self.server.review_sandbox and self.path in ("/api/v1/reviews", "/api/v1/gap-drafts"):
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
                    or len(result["checks"]) > 64):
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
    parser.add_argument("--report", type=Path, help="Optional local probe report path")
    parser.add_argument("--review-sandbox", action="store_true",
                        help="Permit review writes only in a temporary fixture copy")
    parser.add_argument("--impact-sandbox", action="store_true",
                        help="Publish two snapshots of an isolated fixture for impact review")
    parser.add_argument("--long-source-sandbox", action="store_true",
                        help="Extend an isolated specification for source-window resume testing")
    parser.add_argument("--coverage-sandbox", action="store_true", help="Load recorded FIFO counters in an isolated fixture")
    parser.add_argument("--wave-sandbox", action="store_true",
                        help="Register a synthetic VCD in an isolated fixture")
    parser.add_argument("--restart-sandbox", action="store_true",
                        help="Simulate a new Core instance in status responses")
    parser.add_argument("--windowed-sandbox", action="store_true",
                        help="Exercise server-side catalog and source range paging on the fixture")
    args = parser.parse_args()
    if args.windowed_sandbox:
        serve.EAGER_LIMIT = 0
    with TemporaryDirectory(prefix="sael-probe-") as temporary, ThreadingHTTPServer(
            ("127.0.0.1", args.port), ProbeHandler) as server:
        fixture = ROOT / "examples/sync_fifo"
        server.project = (Path(shutil.copytree(fixture, Path(temporary) / "fixture",
            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))) if args.review_sandbox or args.impact_sandbox or args.long_source_sandbox or args.wave_sandbox or args.coverage_sandbox else fixture)
        if args.coverage_sandbox:
            from project_init import record, encode
            source = server.project / 'verif/fifo_sva_coverage.json'
            shutil.copyfile(ROOT / 'evidence/core/fifo-sva-coverage.json', source)
            artifact = record('Artifact', 'ART-PROBE-COVERAGE', artifactKind='coverage',
                              path='verif/fifo_sva_coverage.json', profiles=['default'],
                              contentHash=sha256(source.read_bytes()).hexdigest())
            (server.project / '.sael/artifacts/ART-PROBE-COVERAGE.json').write_bytes(encode(artifact))
        if args.wave_sandbox:
            from project_init import record, encode
            source = server.project / "verif/probe.vcd"
            source.write_text("$timescale 1 ns $end\n$scope module top $end\n"
                                "$var wire 1 ! rd_accept $end\n$var wire 4 @ data_bus $end\n"
                                "$upscope $end\n$enddefinitions $end\n"
                                "#0\n0!\nb1111 @\n#5\n1!\n#10\n0!\nbx1 @\n", encoding="ascii")
            artifact = record("Artifact", "ART-PROBE-WAVE", artifactKind="log",
                              path="verif/probe.vcd", profiles=["default"],
                              contentHash=sha256(source.read_bytes()).hexdigest())
            (server.project / ".sael/ART-PROBE-WAVE.json").write_bytes(encode(artifact))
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
        server.review_sandbox = args.review_sandbox
        server.restart_sandbox = args.restart_sandbox
        server.simulated_restart = False
        server.source_fingerprint = evidence_fingerprint()
        server.state = serve.State(server)
        server.state.refresh()
        if args.impact_sandbox:
            source = server.project / "verif/fifo_sva.sv"
            source.write_text(source.read_text("utf8") + "\n// isolated impact probe\n", encoding="utf8")
            server.state.refresh(verify=True)
        suffix = "?coverageProbe=1" if args.coverage_sandbox else "?restartProbe=1" if args.restart_sandbox else "?waveProbe=1" if args.wave_sandbox else "?impactProbe=1" if args.impact_sandbox else "?reviewProbe=1" if args.review_sandbox else ""
        print(f"PROBE_URL http://127.0.0.1:{server.server_port}/{suffix}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
