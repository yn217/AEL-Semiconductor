"""Check compact comparison controls on the real FIFO fixture."""
import os
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#rtl .row").first).to_be_attached(timeout=20000)
            page.locator("#jump").select_option("REQ-FIFO-003")
            expect(page.locator("#status")).to_contain_text("REQ-FIFO-003")
            assert page.locator("#rtl").bounding_box()["height"] >= 145
            links = page.locator("#links")
            expect(links.locator("button[data-id]").first).to_be_visible()
            assert links.evaluate("el => el.scrollWidth > el.clientWidth")
            assert links.evaluate("el => el.scrollHeight <= el.clientHeight + 1")
            links.locator("button[data-id]").last.focus()
            assert links.evaluate("el => el.scrollLeft") > 0
            links.evaluate("el => {el.scrollLeft=0}")
            expect(page.locator("#interface")).to_be_hidden()
            menu = page.locator("details").filter(has=page.locator("#aux-toggle"))
            menu.locator("summary").click()
            page.locator("#aux-toggle").click()
            expect(page.locator("#aux-toggle")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#interface")).to_be_visible()
            menu.locator("summary").click()
            page.locator("#aux-toggle").click()
            expect(page.locator("#interface")).to_be_hidden()
            links.locator("button[data-id]").first.click()
            expect(page.locator("#rtl mark").first).to_be_visible()
            expect(page.locator("#spec mark").first).to_be_visible()
            expect(page.locator(".link-overlay path[d]").first).to_be_attached()
            output = os.environ.get("AEL_SCREENSHOTS")
            if output:
                folder = Path(output)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(folder / "dark.png"))
                theme_menu = page.locator("details").filter(has=page.locator("#theme"))
                theme_menu.locator("summary").click()
                page.locator("#theme").click()
                page.screenshot(path=str(folder / "light.png"))
            assert not errors, errors
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
