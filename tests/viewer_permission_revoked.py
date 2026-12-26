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
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#verification-sources-open")).to_be_attached(timeout=30000)
                page.evaluate("window.dispatchEvent(new Event('sael:permission-revoked'))")
                expect(page.get_by_role("alert")).to_contain_text("アクセス権限が失効")
                expect(page.locator("#spec")).to_have_count(0)
                page.evaluate("document.body.append(document.createElement('aside'))")
                expect(page.locator("body > aside")).to_have_count(0)
                expect(page.get_by_role("button", name="再読み込み")).to_be_visible()
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
