"""Measure opening a 10k-line source in a fresh browser context.

The OS file cache may be warm. Index construction is outside the measurement.
"""
import argparse
import json
import platform
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from types import SimpleNamespace

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from source_index import Source, version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("samples must be between 1 and 100")
    rows, sources = serve.snapshot()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "bench-10000.sv"
        path.write_text("assign signal = 1'b0;\n" * 10000, encoding="utf8")
        source = Source(path, version(path.stat()))
        sources["ART-BENCH"] = source
        rows.append(dict(id="ART-BENCH", kind="Artifact", artifactKind="rtl",
                         path=path.name, lines=source.lines, hash=source.hash))

        class Fixture(serve.Handler):
            def log_message(self, *_args):
                pass

            def respond(self):
                if self.path != "/api/snapshot":
                    return super().respond()
                payload = dict(records=rows, page=serve.PAGE, snapshotId="bench",
                               session=self.server.state.token)
                self.send(serve.encode(payload))

        with serve.ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
            server.project = serve.PROJECT
            server.state = serve.State(server)
            server.state.versions = (SimpleNamespace(snapshot_id="bench", sources=sources),)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            timings = []
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        browser_version = browser.version
                        for _ in range(args.samples):
                            context = browser.new_context()
                            try:
                                page = context.new_page()
                                page.goto(f"http://127.0.0.1:{server.server_port}/")
                                expect(page.locator("#spec .raw").first).to_be_attached()
                                page.locator("#spec-tabs").get_by_text("＋ ファイル").click()
                                picker = page.get_by_role("dialog", name="左ペインのファイルを開く")
                                picker.get_by_role("searchbox").fill(path.name)
                                result = picker.locator("[data-results] button").first
                                expect(result).to_contain_text(path.name)
                                started = perf_counter()
                                result.click()
                                expect(page.locator("#spec .row").first).to_be_attached()
                                timings.append((perf_counter() - started) * 1000)
                            finally:
                                context.close()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    timings.sort()
    import math
    report = dict(platform=platform.platform(), python=platform.python_version(),
                  browser=browser_version, lines=10000, samples=len(timings),
                  p50Ms=round(timings[math.ceil(len(timings) * .5) - 1], 2),
                  p95Ms=round(timings[math.ceil(len(timings) * .95) - 1], 2),
                  maxMs=round(timings[-1], 2), targetMs=500,
                  cache="fresh browser context; OS cache may be warm")
    report["passed"] = report["p95Ms"] <= report["targetMs"] if len(timings) >= 30 else None
    output = json.dumps(report, indent=2)
    print(output)
    if args.report:
        args.report.write_text(output + "\n", encoding="utf8")
    return int(report["passed"] is False)


if __name__ == "__main__":
    sys.exit(main())
