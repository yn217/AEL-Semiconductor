"""Focused source search and jump check."""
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
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('[data-search-pane="right"]').click()
                dialog = page.locator("#source-search")
                form = dialog.locator("form:not([hidden])").first
                form.locator('input[type="search"]:not([data-file-filter])').fill("wr_accept")
                form.locator("button").click()
                expect(dialog.locator("[data-results] button").first).to_be_visible()
                dialog.locator("[data-results] button").first.click()
                expect(page.locator("#rtl mark").first).to_contain_text("wr_accept")
                expect(dialog).not_to_be_visible()
                page.keyboard.press("Control+f")
                expect(dialog).to_be_visible()
                dialog.locator("[data-close]").click()
                expect(dialog).not_to_be_visible()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
