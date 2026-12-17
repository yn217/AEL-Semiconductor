"""Run a read-only Workbench with an opt-in in-app browser probe."""
import argparse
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
            return self.send(bootstrap + b"\nimport('/__probe.mjs');\n", mime="text/javascript")
        if path == "/__probe.mjs":
            return self.send((ROOT / "tests/inapp_workbench_probe.mjs").read_bytes(),
                             mime="text/javascript")
        return super().respond()

    def do_POST(self):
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
                    or len(result["checks"]) > 40):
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
    args = parser.parse_args()
    with TemporaryDirectory(prefix="sael-probe-") as temporary, ThreadingHTTPServer(
            ("127.0.0.1", args.port), ProbeHandler) as server:
        fixture = ROOT / "examples/sync_fifo"
        server.project = (Path(shutil.copytree(fixture, Path(temporary) / "fixture",
            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))) if args.review_sandbox or args.impact_sandbox else fixture)
        server.profile = None
        server.report = args.report
        server.review_sandbox = args.review_sandbox
        server.source_fingerprint = evidence_fingerprint()
        server.state = serve.State(server)
        server.state.refresh()
        if args.impact_sandbox:
            source = server.project / "verif/fifo_sva.sv"
            source.write_text(source.read_text("utf8") + "\n// isolated impact probe\n", encoding="utf8")
            server.state.refresh(verify=True)
        suffix = "?impactProbe=1" if args.impact_sandbox else "?reviewProbe=1" if args.review_sandbox else ""
        print(f"PROBE_URL http://127.0.0.1:{server.server_port}/{suffix}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
