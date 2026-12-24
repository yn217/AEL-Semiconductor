"""Verify code context margins and per-project persistence in the viewer."""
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
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("#jump").select_option("REQ-FIFO-003-A")
                page.locator('#links [data-id="ANC-RTL-WR-ACCEPT"]').click()
                row = page.locator("#rtl .row").filter(has=page.locator("mark")).first
                expect(row).to_be_visible()
                page.locator("details:has(#source-context) > summary").click()
                setting = page.locator("#source-context")
                expect(setting).to_have_value("0")
                row.evaluate("""row => {
                  const pane=row.closest('#rtl'), header=pane.firstElementChild.getBoundingClientRect().height
                  pane.scrollTop+=row.getBoundingClientRect().top-pane.getBoundingClientRect().top-header-1
                }""")
                setting.select_option("3")
                page.wait_for_function("""() => {
                  const row=document.querySelector('#rtl .row mark')?.closest('.row'), pane=document.querySelector('#rtl')
                  if(!row)return false
                  const r=row.getBoundingClientRect(), p=pane.getBoundingClientRect()
                  return r.top-p.top-pane.firstElementChild.getBoundingClientRect().height >= 3*(r.bottom-r.top)-2
                }""")
                if output := os.environ.get("SAEL_UI_EVIDENCE"):
                    directory = Path(output)
                    directory.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(directory / "code-context-dark.png"))
                    page.locator("details:has(#theme) > summary").click()
                    page.locator("#theme").click()
                    page.screenshot(path=str(directory / "code-context-light.png"))
                page.reload()
                expect(page.locator("#source-context")).to_have_value("3")
                browser.close()
        finally:
            server.shutdown()
            thread.join()
    print("Code context: visible margin and saved setting")


if __name__ == "__main__":
    main()
