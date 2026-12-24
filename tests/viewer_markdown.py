"""Focused check of rendered Markdown and source mode."""
from pathlib import Path
from threading import Thread
import sys
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

if __name__ == "__main__":
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#spec .md-heading").first).to_be_visible()
                expect(page.locator("#spec .md-table").first).to_be_attached()
                expect(page.locator("#spec .md-divider").first).to_be_attached()
                page.locator("details:has(#source-format) > summary").click()
                page.locator("#source-format").click()
                expect(page.locator("#spec .md-table")).to_have_count(0)
                expect(page.locator("#spec .raw").first).to_be_attached()
                page.locator("details:has(#source-format) > summary").click()
                page.locator("#source-format").click()
                expect(page.locator("#spec .md-table").first).to_be_attached()
                page.locator("details:has(#theme) > summary").click()
                page.locator("#theme").click()
                expect(page.locator("#spec .md-heading").first).to_be_visible()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
