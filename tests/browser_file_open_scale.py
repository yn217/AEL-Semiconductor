"""Opt-in B03-like browser file-open benchmark on a generated scale project."""
import argparse
import json
from pathlib import Path
import platform
import sys
from threading import Thread
from time import monotonic

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from acceptance_audit import evidence_fingerprint
from scale_workbench_server import ReadOnlyHandler, ScaleState


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--channel")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    project = args.project.resolve()
    if model_loader.read_object(project / "sael.project.yaml").get("projectId") != "SCALE-BENCH":
        parser.error("Expected a generated SCALE-BENCH project")
    source_fingerprint = evidence_fingerprint()
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), ReadOnlyHandler) as server:
        server.project, server.profile, server.report_path = project, None, None
        server.state = ScaleState(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, **({"channel": args.channel} if args.channel else {}))
                try:
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto(f"http://127.0.0.1:{server.server_port}/open-benchmark")
                    deadline = monotonic() + 600
                    while True:
                        status = page.locator("#status").inner_text()
                        if status == "計測完了":
                            break
                        if status.startswith("Error"):
                            raise RuntimeError(status)
                        if monotonic() > deadline:
                            raise TimeoutError(status)
                        page.wait_for_timeout(250)
                    result = json.loads(page.locator("#result").inner_text())
                    result.update(os=platform.platform(), browser=browser.version,
                                  snapshotMatches=result["snapshotId"] == server.state.versions[0].snapshot_id)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    if evidence_fingerprint() != source_fingerprint:
        raise RuntimeError("Source changed during benchmark; discard measurements")
    result.update(sourceFingerprint=source_fingerprint, sourceUnchanged=True)
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf8")
    print(output, end="")
    if not result["snapshotMatches"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
