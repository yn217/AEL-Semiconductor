"""Focused browser check of registered obligation coverage."""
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
                button = page.locator("#coverage-dashboard-open")
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog = page.get_by_role("dialog", name="網羅性ダッシュボード")
                dialog.locator("[data-registered]").click()
                expect(dialog.locator("[data-status]")).to_contain_text("登録済み義務のみ", timeout=30000)
                expect(dialog.locator("[data-content]")).to_contain_text("計画リンク")
                dialog.get_by_role("button", name="全義務を表示").click()
                expect(dialog.locator("[data-content] table")).to_contain_text("OB-002-01-01")
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
