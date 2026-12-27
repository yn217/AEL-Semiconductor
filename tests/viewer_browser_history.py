"""Verify browser back/forward restores compare selections without external services."""
from pathlib import Path
import os
import sys
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from playwright.sync_api import expect, sync_playwright


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
            page.locator(".command-menu").filter(has=page.locator("#project-open")).locator("summary").click()
            page.locator("#project-open").click()
            settings = page.get_by_role("dialog", name="プロジェクトと表示設定")
            expect(settings.locator("[data-status]")).to_have_text("現行版")
            expect(settings.locator("[data-profile]")).not_to_be_empty()
            settings.locator("[data-close]").click()
            page.locator(".command-menu").filter(has=page.locator("#source")).locator("summary").click()
            page.locator("#source").click()
            page.locator("#spec [data-id=REQ-FIFO-003]").click()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003")
            page.locator("#relation-map").click()
            graph = page.get_by_role("dialog", name="関連マップ")
            expect(graph.locator(".relation-card").first).to_contain_text("REQ-FIFO-003")
            expect(graph.locator("svg path").first).to_be_attached()
            expect(graph.locator(".relation-column").nth(2).locator("button").first).to_be_attached(timeout=30000)
            expect(graph.locator(".relation-column").nth(3).locator("button").first).to_be_attached(timeout=30000)
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / "relation-map-dark.png"))
                page.keyboard.press("Escape")
                page.locator("#theme").click()
                page.locator("#relation-map").click()
                expect(graph.locator("svg path").first).to_be_attached()
                page.screenshot(path=str(out / "relation-map-light.png"))
            graph.locator(".relation-column").nth(2).locator("button").first.click()
            expect(page.locator("#right-kind")).to_have_value("pattern")
            expect(page.locator("#verification .pattern-card").first).to_be_attached()
            page.go_back()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003")
            page.locator("#relation-map").click()
            graph.locator(".relation-column").nth(1).locator("button").first.click()
            expect(graph).to_be_hidden()
            page.locator("#spec [data-id=REQ-FIFO-003-A]").click()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
            page.go_back()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003")
            page.go_forward()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
            page.locator("#back").click()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003")
            page.locator("#next").click()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
