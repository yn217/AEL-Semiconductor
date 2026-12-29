"""Serve the generated bundle-scale fixture read-only for in-app browser measurements."""
import argparse
from datetime import datetime, timezone
import json
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import serve
import source_index
import release_bundle


def benchmark_commit():
    """Return HEAD only when every served runtime input belongs to that commit."""
    root = Path(__file__).resolve().parents[1]
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args],
                              capture_output=True, text=True, check=False)
    try:
        commit = git("rev-parse", "HEAD")
        clean = git("diff", "--quiet", "HEAD", "--")
        files = {p.relative_to(root).as_posix() for p in release_bundle.runtime_sources()}
        files.update("viewer/" + serve.resolve_static(name) for name in serve.STATIC)
        files.update("tests/" + name for name in (
            "scale_workbench_server.py", "scale_browser_probe.html", "release_browser_probe.mjs"))
        tracked = git("ls-files", "--error-unmatch", "--", *sorted(files))
        if commit.returncode == clean.returncode == tracked.returncode == 0:
            return commit.stdout.strip()
    except (OSError, ValueError):
        pass
    return None


class ScaleState(serve.State):
    def refresh(self, *, cancel_event=None, progress=None, verify=False):
        with self.lock:
            previous = self.versions[0] if self.versions else None
            model = model_loader.load(self.project, self.profile, previous=previous,
                allow_bundles=True, cancel_event=cancel_event, progress=progress, verify=verify)
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            if progress:
                progress("browse", 0, None)
            return self.publish(model, cancel_event=cancel_event)


class ReadOnlyHandler(serve.Handler):
    def log_message(self, *_args):
        pass

    def send_header(self, keyword, value):
        # Only the isolated benchmark server permits its same-origin probe
        # frame. The production handler retains frame-ancestors 'none'.
        if keyword.lower() == "content-security-policy" and self.path == "/?metrics=1":
            value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        return super().send_header(keyword, value)

    def do_POST(self):
        if self.path == "/benchmark-result":
            if not self.server.state.versions:
                return self.error(503, "Index not published")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("invalid size")
                report = json.loads(self.rfile.read(length))
                if not isinstance(report, dict):
                    raise ValueError("invalid report")
                report["receivedAt"] = datetime.now(timezone.utc).isoformat()
                report["expectedSnapshotId"] = self.server.state.versions[0].snapshot_id
                report["snapshotMatches"] = report.get("snapshotId") == report["expectedSnapshotId"]
                if self.server.report_path:
                    self.server.report_path.parent.mkdir(parents=True, exist_ok=True)
                    self.server.report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
                print("BROWSER_BENCHMARK " + json.dumps(report), flush=True)
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
            except (ValueError, UnicodeError):
                self.error(400, "Invalid benchmark result")
            return
        if self.path == "/api/v1/index/cancel":
            return super().do_POST()
        self.error(403, "Scale measurement server is read-only")

    def do_GET(self):
        if self.path.startswith("/release-benchmark?"):
            data = Path(__file__).with_name("scale_browser_probe.html").read_bytes().replace(
                b"/scale_browser_probe.mjs", b"/release_browser_probe.mjs")
            return self.send(data, mime="text/html; charset=utf-8")
        if self.path == "/release-benchmark-meta":
            if not self.server.state.versions:
                return self.error(503, "Index not published")
            model = self.server.state.versions[0]
            return self.send(serve.encode(dict(snapshotId=model.snapshot_id, profileId=model.profile,
                baselineCommit=benchmark_commit(),
                fixtureDigest=model.snapshot_id, fixture=dict(requirements=len(model.by_kind.get("Requirement", [])),
                traces=len(model.by_kind.get("Trace", [])), rtlLines=model.sources["ART-SCALE-RTL"].lines))))
        if self.path in ("/benchmark", "/open-benchmark", "/startup-benchmark", "/calibration", "/diagnostic",
                         "/release-benchmark", "/release_browser_probe.mjs", "/scale_browser_probe.mjs"):
            name = ("release_browser_probe.mjs" if self.path == "/release_browser_probe.mjs" else
                    "scale_browser_probe.mjs" if self.path.endswith(".mjs") else "scale_browser_probe.html")
            data = Path(__file__).with_name(name).read_bytes()
            if self.path == "/release-benchmark":
                data = data.replace(b"/scale_browser_probe.mjs", b"/release_browser_probe.mjs")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8" if name.endswith("html") else "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--port", type=int, default=8794)
    parser.add_argument("--report", type=Path, help="Save the browser measurement locally")
    args = parser.parse_args()
    project = args.project.resolve()
    config = model_loader.read_object(project / "sael.project.yaml")
    if config.get("projectId") != "SCALE-BENCH":
        parser.error("Expected a generated SCALE-BENCH project")
    with serve.WorkbenchHTTPServer(("127.0.0.1", args.port), ReadOnlyHandler) as server:
        server.project, server.profile = project, None
        server.report_path = args.report
        server.state = ScaleState(server)
        print(f"http://127.0.0.1:{server.server_port}/?metrics=1", flush=True)
        server.state.poll()
        server.serve_forever()


if __name__ == "__main__":
    main()
