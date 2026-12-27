"""Focused Workbench browser check for AXI write arbitration trace navigation."""
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from viewer_helpers import enable_follow, show_candidate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = ROOT / "examples/axi_write_arbiter"
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator('#jump option[value="REQ-AWA-002"]')).to_be_attached(timeout=30000)
            # FX-03 covers arbitration, W ownership, LAST and B routing.
            # FX-04 covers stalled AW and W payloads.
            for requirement, pattern in (("REQ-AWA-001", "VP-AWA-01"),
                                         ("REQ-AWA-002", "VP-AWA-02"),
                                         ("REQ-AWA-003", "VP-AWA-04"),
                                         ("REQ-AWA-004", "VP-AWA-05"),
                                         ("REQ-AWA-005", "VP-AWA-06"),
                                         ("REQ-AWA-005", "VP-AWA-07")):
                page.locator("#jump").select_option(requirement)
                enable_follow(page)
                show_candidate(page)
                expect(page.locator("#spec .raw").first).to_be_attached()
                expect(page.locator("#rtl [data-source-line]").first).to_be_attached()
                expect(page.locator("#spec mark").filter(has_text=requirement)).to_have_count(1)
                expect(page.locator("#rtl mark").first).to_be_attached()
                page.locator("#right-kind").select_option("pattern")
                page.locator(f'#verification .pattern-index button[data-id="{pattern}"]').click()
                card = page.locator(f'#verification .pattern-card').filter(has_text=pattern).first
                expect(card).to_be_visible()
                page.locator("#right-kind").select_option("sva")
                show_candidate(page)
                expect(page.locator("#verification")).to_be_visible()
                expect(page.locator("#right-kind")).to_have_value("sva")
                pick = page.locator("#verification").get_by_role("button", name="SVA / Checker ファイルを選択")
                if pick.is_visible():
                    pick.click()
                    dialog = page.get_by_role("dialog", name="比較ファイルを開く")
                    dialog.get_by_role("searchbox").fill("axi_write_arbiter_sva.sv")
                    dialog.get_by_role("button", name="verif/axi_write_arbiter_sva.sv · sva").click()
                expect(page.locator("#verification [data-source-line]").first).to_be_attached()
                expect(page.locator("#verification")).to_contain_text("assert property")
                page.locator("#right-kind").select_option("rtl")
                expect(page.locator("#links")).not_to_be_empty()
                assert page.locator("#jump").input_value() == requirement
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
