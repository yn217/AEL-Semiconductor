"""Check independent-review target selection with a compact snapshot."""
from pathlib import Path
import sys
from unittest.mock import patch
from browser_compare_scroll import local_server, sync_playwright


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import serve
    with patch.object(serve, "EAGER_LIMIT", 0), local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url)
            assert page.evaluate("async () => (await (await fetch('/api/snapshot')).json()).windowed")
            page.locator("#spec .raw").first.wait_for()
            page.locator("details").filter(has=page.locator("#ai-open")).last.locator("summary").click()
            page.locator("#ai-open").click()
            page.locator("#task-dialog [data-kind]").select_option("review_conflict")
            page.locator("#task-dialog input[aria-label='レビューリンクを検索']").fill("TR-RTL-001")
            trace = page.locator("#task-dialog [data-trace]")
            trace.locator("option").first.wait_for(state="attached")
            trace.select_option("TR-RTL-001")
            with page.expect_response(lambda r: r.url.endswith("/api/v1/tasks/reviews/plan")) as response:
                page.locator("#task-dialog [data-plan]").click()
            assert response.value.ok, response.value.text()
        finally:
            browser.close()
    print("Windowed task target: PASS")


if __name__ == "__main__":
    main()
