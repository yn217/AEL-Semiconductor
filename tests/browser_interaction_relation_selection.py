"""Verify relation-tab selection against the local FIFO workbench."""
from pathlib import Path
from threading import Thread
import os
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    def open_view():
                        menu = page.locator("details:has(#interaction-preview-open)")
                        if not menu.evaluate("e => e.open"):
                            menu.locator("summary").click()
                        page.locator("#interaction-preview-open").click()
                        return page.get_by_role("dialog", name="動作組合せ候補")
                    dialog = open_view()
                    dialog.locator("[data-left=READ][data-right=WRITE]").click(timeout=20000)
                    dialog.locator("[data-kind=before]").click()
                    expect(dialog.locator("[data-cases] h3")).to_contain_text("READ / WRITE", timeout=15000)
                    directory = os.environ.get("SAEL_SCREENSHOT_DIR")
                    if directory:
                        path = Path(directory)
                        path.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(path / "relations-dark.png"))
                        page.keyboard.press("Escape")
                        theme = page.locator("#theme")
                        menu = page.locator("details.command-menu").filter(has=theme)
                        if not menu.evaluate("e => e.open"):
                            menu.locator("summary").click()
                        theme.click()
                        dialog = open_view()
                        dialog.locator("[data-left=READ][data-right=WRITE]").click(timeout=20000)
                        dialog.locator("[data-kind=before]").click()
                        expect(dialog.locator("[data-cases] h3")).to_contain_text("READ / WRITE", timeout=15000)
                        page.screenshot(path=str(path / "relations-light.png"))
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
