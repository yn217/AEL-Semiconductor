"""Verify relationship inspector metadata and source navigation on the FIFO project."""
from pathlib import Path
import os
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = ROOT / "examples/sync_fifo"
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            server_errors = []
            page.on("response", lambda response: server_errors.append(response.url) if response.status >= 500 else None)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator("#jump").select_option("REQ-FIFO-003-A")
            # Exercise the overflow affordance independently of viewport size.
            page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:true}))")
            page.locator("#trace-list-toggle").click()
            expect(page.locator("#dock-links-tab")).to_be_focused()
            expect(page.locator("#trace-dock-body")).to_be_visible()
            expect(page.locator("[data-trace-count]")).to_contain_text("承認済み")
            status = page.locator('.trace-status-links button:not(:disabled)').first
            status.click()
            expect(status).to_have_attribute('aria-pressed', 'true')
            status.click()
            expect(page.locator('[data-trace-filter]')).to_have_value('all')
            page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:false}))")
            expect(page.locator("#trace-list-toggle")).to_be_hidden()
            page.evaluate("window.lastSelection=null; window.addEventListener('sael:selection-context',e=>window.lastSelection=e.detail)")
            check = page.locator("#dock-links tbody input[type=checkbox]").first
            check.check()
            expect(page.locator(".trace-selection-tools [role=status]")).to_contain_text("選択 1 /")
            assert page.evaluate("window.lastSelection.related.length") == 1
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / "multiselect-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(out / "multiselect-light.png"))
                page.locator("#theme").evaluate("e => e.click()")
            check.uncheck()
            page.get_by_role("button", name="表示ページを追加").click()
            assert page.evaluate("window.lastSelection.related.length") >= 1
            page.get_by_role("button", name="選択解除").click()
            assert page.evaluate("window.lastSelection.related.length") == 0
            page.locator("#dock-links tbody button").first.click()
            detail = page.locator("[data-trace-detail]")
            expect(detail).to_contain_text("implemented_by")
            expect(detail).to_contain_text("REQ-FIFO-003-A")
            expect(detail.get_by_role("button", name="specs/fifo.md", exact=False).first).to_be_visible()
            target = detail.get_by_role("button", name="対応範囲 ·", exact=False)
            expect(target).to_contain_text("rtl/sync_fifo.sv")
            target.click()
            expect(page.locator("#rtl mark").first).to_be_visible()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
            assert not server_errors, server_errors
            assert not page_errors, page_errors
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / "trace-inspector-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(out / "trace-inspector-light.png"))
        finally:
            browser.close()
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
