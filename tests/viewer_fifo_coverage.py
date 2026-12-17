"""Open a generated FIFO coverage artifact in the Workbench."""
from pathlib import Path
from threading import Thread
import sys
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    project = Path(sys.argv[1]).resolve()
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = project
        server.state = serve.State(server)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
                    page.locator("#artifact-tabs").get_by_text("＋ ファイル").click()
                    picker = page.get_by_role("dialog", name="比較ファイルを開く")
                    picker.get_by_role("searchbox").fill("fifo_sva_coverage.json")
                    expect(picker.locator("[data-results] button").first).to_contain_text("fifo_sva_coverage.json")
                    picker.locator("[data-results] button").first.click()
                    expect(page.locator("#verification")).to_contain_text("posedge_antecedent_hits")
                    expect(page.locator("#verification")).to_contain_text("a_full_reject")
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
