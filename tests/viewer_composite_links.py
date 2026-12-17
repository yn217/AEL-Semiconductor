"""E2E-CMP-02: composite requirement links remain indirect and deduplicated."""
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project, server.profile = ROOT / "examples/sync_fifo", None
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1600, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#spec [data-id=REQ-FIFO-003]").click()
                    links = page.locator("#links")
                    expect(links).to_contain_text("直接 0")
                    expect(links).to_contain_text("子要求経由 3")
                    expect(links).to_contain_text("4 範囲")
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=2)


if __name__ == "__main__":
    main()
