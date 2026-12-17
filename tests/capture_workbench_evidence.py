"""Capture actual browser interactions for visual review. Uses the DEMO fixture."""
import argparse
from pathlib import Path
import sys
from threading import Thread
from datetime import datetime, timezone
import json
import hashlib

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from acceptance_audit import evidence_fingerprint


def file_digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            result.update(chunk)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / ".sael-cache/ui-evidence/mvp")
    args = parser.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    events = []
    videos = {}
    fingerprint = evidence_fingerprint()
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        snapshot = server.state.versions[0].snapshot_id
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            for theme in ("dark", "light"):
                context = browser.new_context(viewport={"width": 1920, "height": 1080},
                    record_video_dir=str(args.out / "video"), record_video_size={"width": 1920, "height": 1080})
                page = context.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
                if theme == "light":
                    page.locator("#theme").click()

                def capture(name):
                    filename = f"{theme}-{name}.png"
                    page.screenshot(path=str(args.out / filename))
                    events.append({"theme": theme, "screen": filename,
                                   "at": datetime.now(timezone.utc).isoformat()})

                capture("spec-rtl")
                page.locator("#source").click()
                page.locator("#spec [data-id=REQ-FIFO-003]").click()
                page.locator("#follow").click()
                expect(page.locator("#links button").first).to_be_attached()
                capture("multiple-links")
                page.locator("#spec [data-id=REQ-FIFO-003-A]").click()
                page.locator("#source").click()
                page.locator("#right-kind").select_option("pattern")
                expect(page.locator("#verification .pattern-card").first).to_be_visible()
                capture("spec-pattern")
                page.locator("#right-kind").select_option("sva")
                expect(page.locator("#verification .row").first).to_be_attached()
                capture("spec-sva")
                page.locator("#spec-tabs").get_by_text("＋ ファイル").click()
                picker = page.get_by_role("dialog", name="左ペインのファイルを開く")
                picker.get_by_role("searchbox").fill("sync_fifo.sv")
                expect(picker.locator("[data-results] button").first).to_contain_text("sync_fifo.sv")
                picker.locator("[data-results] button").first.click()
                expect(page.locator("#spec .row").first).to_be_attached()
                capture("rtl-sva")
                page.locator("#spec-tabs").get_by_text("追従表示").click()
                page.locator("#swap").click()
                capture("swapped")
                page.locator("#nav-collapse").click()
                expect(page.locator("#nav-collapse")).to_have_attribute("aria-expanded", "false")
                capture("navigation-collapsed")
                page.locator("#matrix-open").click()
                expect(page.locator("#matrix tbody tr").first).to_be_visible()
                capture("matrix")
                context.close()  # Finalizes the recording.
                video = Path(page.video.path()).relative_to(args.out)
                videos[theme] = {"path": video.as_posix(),
                                 "sha256": file_digest(args.out / video)}
        finally:
            browser.close()
            server.shutdown()
    if evidence_fingerprint() != fingerprint:
        raise RuntimeError("Source tree changed during capture; capture again.")
    for event in events:
        event["sha256"] = file_digest(args.out / event["screen"])
    (args.out / "capture.json").write_text(json.dumps(
        {"fixture": "DEMO-FIFO", "snapshotId": snapshot, "sourceFingerprint": fingerprint,
         "viewport": [1920, 1080], "events": events, "videos": videos,
         "review": "Independent review pending"}, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
