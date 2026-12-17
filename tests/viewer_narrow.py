from viewer_helpers import enable_follow, show_candidate
"""Check pane switching and selection retention on narrow screens."""
from pathlib import Path
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 375, "height": 800})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#spec")).to_be_visible()
            expect(page.locator("#rtl")).to_be_hidden()
            expect(page.locator("#nav-collapse")).to_have_attribute("aria-expanded", "false")
            page.locator("#source").click()
            page.locator("#spec [data-id=REQ-FIFO-003-A]").click()
            enable_follow(page)
            show_candidate(page)
            expect(page.locator("#rtl .row").first).to_be_visible()
            expect(page.locator("#spec")).to_be_hidden()
            page.locator('#pane-switch [data-pane="spec"]').click()
            expect(page.locator("#spec")).to_be_visible()
            expect(page.locator("#status")).to_contain_text("REQ-FIFO-003-A")
            for width in (375, 600, 900):
                page.set_viewport_size({"width": width, "height": 800})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 1280, "height": 720})
            expect(page.locator("#spec")).to_be_visible()
            expect(page.locator("#rtl")).to_be_visible()
            expect(page.locator("#pane-switch")).to_be_hidden()
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
