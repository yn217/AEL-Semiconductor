"""Verify retry after a failed real windowed trace request."""
from pathlib import Path
import sys
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    # Exercise the large-project transport on the small, deterministic FIFO.
    with patch.object(serve, "EAGER_LIMIT", 0), local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            attempts = []

            def intercept(route):
                attempts.append(route.request.url)
                if len(attempts) == 1:
                    route.fulfill(status=503, body="Unavailable")
                else:
                    route.continue_()

            page.route("**/impact-edges/**", intercept)
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-003-A")
            page.locator("#right-kind").select_option("rtl")
            preview = page.locator("#candidate-preview")
            if preview.is_visible() and preview.get_attribute("aria-pressed") != "true":
                preview.click()
            retry = page.get_by_role("button", name="関連線を再試行")
            expect(retry).to_be_visible(timeout=15000)
            with page.expect_response(lambda response: "/impact-edges/" in response.url
                                      and response.status == 200) as recovered:
                retry.click()
            edges = recovered.value.json()
            assert edges["groups"], edges
            expect(retry).to_be_hidden(timeout=15000)
            expect(page.locator('.link-overlay path[d]:not([d=""])').first).to_be_attached(timeout=15000)
            assert len(attempts) >= 2, attempts
        finally:
            browser.close()


if __name__ == "__main__":
    main()
