from viewer_helpers import enable_follow, show_candidate
"""Focused headless regression for visible link lines (requires Playwright and Edge)."""
from pathlib import Path
import argparse
from contextlib import ExitStack
import json
import shutil
from tempfile import TemporaryDirectory
import sys
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path, help="Optional directory for dark/light screenshots")
    parser.add_argument("--windowed", action="store_true", help="Exercise server-side paged links")
    parser.add_argument("--compact", action="store_true", help="Exercise compact link summaries and detail fetches")
    parser.add_argument("--many", action="store_true", help="Exercise paging many reasons for one anchor")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    if args.windowed or args.compact or args.many:
        serve.EAGER_LIMIT = 0
    if args.compact or args.many:
        import browse
        browse.IMPLEMENTATION_WINDOW_LIMIT = 0
    with ExitStack() as stack, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        if args.many:
            folder = Path(stack.enter_context(TemporaryDirectory())) / "fixture"
            server.project = shutil.copytree(serve.PROJECT, folder, ignore=shutil.ignore_patterns(".sael-cache"))
            traces = folder / ".sael/traces"
            template = json.loads((traces / "TR-RTL-003-A.json").read_text("utf8"))
            for i in range(45):
                row = dict(template, id=f"TR-EXTRA-{i:03}", title=f"Extra {i}", rationale=f"Extra reason {i}")
                (traces / (row["id"] + ".json")).write_text(json.dumps(row, ensure_ascii=False), encoding="utf8")
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
            page.locator("#jump").select_option("REQ-FIFO-003-A")
            enable_follow(page)
            show_candidate(page)
            trace_requests = []
            page.on("request", lambda request: trace_requests.append(request.url) if "/impact-reasons/" in request.url else None)
            page.locator("#links [data-link-reasons]").first.click()
            reasons = page.get_by_role("dialog", name="関連リンクの根拠")
            expect(reasons.locator("article").first).to_be_visible()
            expect(reasons.locator("article p").first).not_to_be_empty()
            if args.compact or args.many:
                assert trace_requests, "compact trace details were not fetched"
            if args.many:
                reasons.locator("[data-next]").click()
                expect(reasons.locator("[data-page]")).to_contain_text("21–40")
                reasons.locator("[data-next]").click()
                expect(reasons.locator("[data-page]")).to_contain_text("41–")
                expect(reasons.locator("[data-next]")).to_be_disabled()
            reasons.get_by_role("button", name="閉じる").click()
            lines = page.locator(".link-overlay > path[d]:not([d=\"\"])").first
            expect(lines).to_be_visible()
            page.locator("#link-lines").click()
            expect(lines).to_be_hidden()
            page.locator("#link-lines").click()
            expect(lines).to_be_visible()
            if args.screenshots:
                page.screenshot(path=str(args.screenshots / "dark.png"))
            page.locator('details:has(#theme) > summary').click()
            page.locator("#theme").click()
            expect(lines).to_be_visible()
            if args.screenshots:
                page.screenshot(path=str(args.screenshots / "light.png"))
            page.locator("#swap").click()
            expect(lines).to_be_visible()
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
