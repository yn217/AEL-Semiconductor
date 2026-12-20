"""Review one local candidate in an isolated FIFO project."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.locator("details:has(#decision-preview-open) > summary").click()
                        page.locator("#decision-preview-open").click()
                        dialog = page.get_by_role("dialog", name="決定表の候補評価")
                        cell = dialog.locator("tbody td button").first
                        expect(cell).to_be_visible(timeout=30000)
                        cell.click()
                        dialog.locator("[data-detail] button").first.click()
                        review = page.get_by_role("dialog", name="決定規則の候補レビュー")
                        expect(review.locator("[data-rule] pre")).to_be_visible()
                        expect(review.locator("[data-anchors] pre").first).to_be_visible()
                        review.locator("[data-reviewer]").fill("test-reviewer")
                        review.locator("[data-reason]").fill("Fixture source comparison")
                        review.locator("[data-approve]").click()
                        expect(review).not_to_be_visible()
                        expect(dialog.locator("tbody td button").first).to_contain_text("記述あり")
                        assert (project / ".sael-workbench/decision-rule-reviews.sqlite").is_file()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
