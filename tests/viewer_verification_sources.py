"""Focused browser check for registered verification source links."""
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                button = page.locator("#verification-sources-open")
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog = page.get_by_role("dialog", name="検証実装の根拠")
                dialog.locator("[data-pattern]").fill("VP-FIFO-002-01")
                dialog.get_by_role("button", name="表示", exact=True).click()
                expect(dialog.locator("[data-rows]")).to_contain_text("TR-CP-002-01-CP-01", timeout=30000)
                dialog.get_by_role("button", name="意味レビュー").first.click()
                try:
                    expect(dialog.locator("[data-review]")).to_contain_text("関連レビュー", timeout=15000)
                except AssertionError:
                    print("REVIEW STATUS", ascii(dialog.locator("[data-review]").inner_text()))
                    raise
                expect(dialog.get_by_role("button", name="判断を保存")).to_be_disabled()
                expect(dialog.locator("[data-review]")).to_contain_text("観測対象")
                expect(dialog.locator("[data-review] pre")).not_to_have_text("取得中…", timeout=15000)
                expect(dialog.locator("[data-review] pre")).not_to_contain_text("取得できません")
                anchor = dialog.locator("[data-rows]").get_by_role("button", name="ANC-SVA-A-EMPTY-REJECT", exact=False)
                expect(anchor).to_be_visible()
                anchor.click()
                expect(dialog).not_to_be_visible()
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
