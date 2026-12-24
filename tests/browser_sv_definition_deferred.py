"""Exercise the viewer's pending definition state with an isolated slow lookup."""
from pathlib import Path
import sys
from threading import Event, Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
import sv_adapter


def main():
    release = Event()
    original = sv_adapter.definition_in_profile
    def slow(*args):
        release.wait(10)
        return original(*args)
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(sv_adapter, "definition_in_profile", side_effect=slow), sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.set_default_timeout(10000)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#jump").select_option("REQ-FIFO-002")
                    page.locator("#rtl .row").first.wait_for()
                    page.locator("#definition-open").locator("xpath=ancestor::details/summary").click()
                    page.locator("#definition-open").click()
                    dialog = page.get_by_role("dialog", name="RTL 定義へ移動")
                    dialog.locator("select").first.select_option("25")
                    option = dialog.locator("select").nth(1).locator("option").filter(has_text="occupancy").first
                    dialog.locator("select").nth(1).select_option(option.get_attribute("value"))
                    dialog.get_by_role("button", name="定義へ移動").click()
                    expect(page.locator("#notice")).to_contain_text("RTL定義索引を準備中")
                    release.set()
                    expect(page.locator("#notice")).to_contain_text("occupancy の定義", timeout=15000)
                finally:
                    release.set()
                    browser.close()
        finally:
            release.set()
            server.shutdown()
            thread.join()
            server.state.definition_jobs.close()


if __name__ == "__main__":
    main()
