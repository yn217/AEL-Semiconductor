"""Exercise manual source tabs without running the full browser suite."""
from pathlib import Path
from threading import Thread
import os
import sys
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

if __name__ == "__main__":
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            bar = page.locator("#artifact-tabs")
            expect(bar.get_by_text("＋ ファイル")).to_be_visible(timeout=20000)
            specs = page.locator("#spec-tabs")
            specs.get_by_text("＋ ファイル").click()
            spec_dialog = page.get_by_role("dialog", name="左ペインのファイルを開く")
            spec_dialog.get_by_role("searchbox").fill("fifo.md")
            expect(spec_dialog.locator("[data-results] button").first).to_contain_text("fifo.md")
            spec_dialog.locator("[data-results] button").first.click()
            expect(specs.locator("button.on")).to_contain_text("📌")
            expect(page.locator("#spec .raw").first).to_be_attached()
            bar.get_by_text("＋ ファイル").click()
            dialog = page.get_by_role("dialog", name="比較ファイルを開く")
            dialog.get_by_role("button", name="rtl", exact=False).first.click()
            expect(bar.locator("button.on")).to_contain_text("📌")
            expect(specs.locator("button.on")).to_contain_text("📌")
            expect(page.locator("#rtl .row").first).to_be_attached()
            bar.get_by_text("＋ ファイル").click()
            dialog.get_by_role("searchbox").fill("sva")
            expect(dialog.locator("[data-results] button").first).to_contain_text("sva")
            dialog.locator("[data-results] button").first.click()
            expect(page.locator("#verification .row").first).to_be_attached()
            bar.locator("button.on").count()
            expect(bar.locator("button.on")).to_contain_text("📌")
            # Selecting a tab repaints the bar. Keyboard focus must survive that repaint.
            bar.get_by_role("tab", selected=True).focus()
            page.keyboard.press("ArrowLeft")
            expect(bar.get_by_role("tab", selected=True)).to_be_focused()
            expect(page.locator("#rtl")).to_be_visible()
            bar.locator("button").filter(has_text="📌").first.click()
            expect(page.locator("#rtl")).to_be_visible()
            if os.environ.get("SAEL_UI_EVIDENCE"):
                output = Path(os.environ["SAEL_UI_EVIDENCE"])
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / "artifact-tabs-dark.png"))
                page.locator("#theme").click()
                page.screenshot(path=str(output / "artifact-tabs-light.png"))
                page.locator("#theme").click()
            page.locator('[data-max-pane="right"]').click()
            expect(page.locator("#spec")).to_be_hidden()
            page.locator("#swap").click()
            expect(page.locator("#rtl")).to_be_visible()
            expect(bar.locator("button.on")).to_contain_text("📌")
            page.locator('[data-max-pane="right"]').click()
            expect(page.locator("#spec")).to_be_visible()
            page.locator("#back").click()
            expect(page.locator("#spec")).to_be_hidden()
            page.locator("#next").click()
            expect(page.locator("#spec")).to_be_visible()
            bar.get_by_text("追従表示").click()
            expect(bar.get_by_text("追従表示")).to_have_class("on")
            specs.get_by_text("追従表示").click()
            expect(specs.get_by_text("追従表示")).to_have_class("on")
            assert not errors, errors
        finally:
            browser.close()
            server.shutdown()
