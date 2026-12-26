"""Check source text sizing, line position and preference in the browser."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                menu = page.locator("details:has(#theme) > summary")
                def close_menu():
                    if menu.evaluate("e => e.parentElement.open"):
                        menu.click()
                def open_menu():
                    if not menu.evaluate("e => e.parentElement.open"):
                        menu.click()
                menu.click()
                page.get_by_label("原文の文字サイズ").select_option("large")
                expect(page.locator("body")).to_have_attribute("data-source-size", "large")
                page.locator("#theme").click()
                close_menu()
                expect(page.locator("#rtl [data-source-line]").first).to_be_visible(timeout=30000)
                evidence = os.environ.get("SAEL_EVIDENCE_DIR")
                if evidence:
                    out = Path(evidence); out.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(out / "source-density-light.png"))
                open_menu(); page.locator("#theme").click(); close_menu()
                if evidence:
                    page.screenshot(path=str(out / "source-density-dark.png"))
                page.reload()
                expect(page.locator("body")).to_have_attribute("data-source-size", "large", timeout=30000)
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
