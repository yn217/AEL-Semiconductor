"""Read specifications while the initial index is still pending."""
from pathlib import Path
from threading import Thread
import sys
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            ready = False
            def snapshot(route):
                if ready:
                    route.continue_()
                else:
                    route.fulfill(status=202, json=dict(jobId="INDEXJOB-TEST", session=server.state.token))
            def job(route):
                route.fulfill(json=dict(data=dict(state="completed" if ready else "running")))
            page.route("**/api/snapshot", snapshot)
            page.route("**/api/v1/index/jobs/*", job)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator("#index-preview-open").click()
            dialog = page.locator("#index-preview-dialog")
            spec = dialog.locator("section").filter(has=page.get_by_role("heading", name="仕様", exact=True))
            expect(spec.locator("[data-text]")).to_contain_text("FIFO")
            spec.locator("[data-path]").fill("../outside.md")
            spec.locator("form button").click()
            expect(spec.locator("[data-status]")).to_contain_text("読み込めません")
            dialog.locator("[data-close]").click()
            server.state.refresh()
            ready = True
            expect(page.locator("#index-preview-open")).to_be_hidden(timeout=20000)
            expect(page.locator("#spec .raw").first).to_be_attached()
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
