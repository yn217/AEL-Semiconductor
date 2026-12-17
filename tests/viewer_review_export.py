"""Verify a scoped review download from the Workbench."""
import json
from pathlib import Path
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator("#export-open").click()
            dialog = page.get_by_role("dialog", name="レビュー出力")
            dialog.locator("[data-ids]").fill("REQ-FIFO-003-A")
            dialog.locator("[data-kind]").select_option("json")
            with page.expect_download() as result:
                dialog.get_by_role("button", name="ファイルを出力").click()
            data = json.loads(Path(result.value.path()).read_text("utf8"))
            assert data["snapshotId"] == server.state.versions[0].snapshot_id
            assert [r["id"] for r in data["requirements"]] == ["REQ-FIFO-003-A"]
            expect(dialog).to_contain_text("出力を準備しました")
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
