"""Verify checkpoint evidence and log navigation against a real FIFO run project."""
import argparse
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Output of tests/run_fifo_sim.py")
    args = parser.parse_args()
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = args.project.resolve()
        server.state = serve.State(server)
        model = server.state.refresh()
        if model.runs.get("EV-FIFO-VERILATOR") != "current":
            raise ValueError("A current FIFO simulation project is required")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator("#jump").select_option("REQ-FIFO-002")
            page.locator("#right-kind").select_option("evidence")
            pane = page.locator("#verification")
            expect(pane.locator(".compare-evidence strong")).to_have_text("実行証跡 · PASS")
            expect(pane.locator(".compare-evidence")).to_contain_text("コマンド記録一致")
            pane.get_by_role("button", name="証跡原文 ·", exact=False).click()
            expect(pane.locator("mark")).to_have_text("CASE_PASS VP-FIFO-002-01")
            expect(pane.locator("mark")).to_be_in_viewport()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-002")
        finally:
            browser.close()
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
