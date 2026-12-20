"""Check opt-in RTL design-unit navigation in the browser."""
from pathlib import Path
from threading import Thread
import os
import re
import time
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
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                outline_requests = []
                page.on("request", lambda req: outline_requests.append(req.url)
                        if "/api/v1/sv-outline?" in req.url else None)
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#rtl .row").first).to_be_visible()
                guide = page.locator('#rtl [data-source-line="30"]')
                expect(guide).to_have_attribute("style", "--code-indent:4ch")
                assert guide.evaluate("el => getComputedStyle(el,'::before').backgroundImage.includes('gradient')")
                assert not outline_requests
                page.locator("details:has(#sv-outline-open) > summary").click()
                page.locator("#sv-outline-open").click()
                dialog = page.get_by_role("dialog", name="RTL 設計単位")
                expect(dialog).to_be_visible()
                dialog.locator("[data-track]").click()
                crumb = page.get_by_role("navigation", name="RTL の現在位置")
                expect(crumb).to_be_visible()
                row = page.locator('#rtl [data-source-line="26"]')
                row.evaluate("""row => {
                    const pane=row.closest('#rtl'), header=pane.firstElementChild.getBoundingClientRect().height
                    pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-header-1
                }""")
                expect(crumb).to_contain_text(re.compile(r"\.sv · L2[56]"))
                expect(crumb.get_by_role("button", name="設計単位 sync_fifo", exact=False)).to_be_visible()
                if output := os.environ.get("SAEL_UI_EVIDENCE"):
                    directory = Path(output)
                    directory.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(directory / "rtl-breadcrumb-dark.png"))
                    page.locator("details:has(#theme) > summary").click()
                    page.locator("#theme").click()
                    page.screenshot(path=str(directory / "rtl-breadcrumb-light.png"))
                crumb.get_by_role("button", name="設計単位 sync_fifo", exact=False).click()
                expect(crumb).to_contain_text(re.compile(r"\.sv · L[1-9](?:\D|$)"))
                crumb.get_by_role("button", name="追跡を停止").click()
                expect(crumb).to_be_hidden()
                page.locator("details:has(#code-minimap-toggle) > summary").click()
                page.locator("#code-minimap-toggle").click()
                minimap = page.get_by_role("slider", name="表示範囲のミニマップ")
                expect(minimap).to_be_visible()
                if output := os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=str(Path(output) / "rtl-minimap.png"))
                minimap.focus()
                minimap.press("End")
                end_scroll = page.locator("#rtl").evaluate("el => el.scrollTop")
                assert end_scroll > 0
                minimap.press("Home")
                for _ in range(30):
                    if page.locator("#rtl").evaluate("el => el.scrollTop") < end_scroll:
                        break
                    time.sleep(.1)
                assert page.locator("#rtl").evaluate("el => el.scrollTop") < end_scroll
                page.locator("details:has(#code-minimap-toggle) > summary").click()
                page.locator("#code-minimap-toggle").click()
                expect(minimap).to_be_hidden()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
    print("RTL breadcrumb: opt-in, scroll, jump and stop verified")


if __name__ == "__main__":
    main()
