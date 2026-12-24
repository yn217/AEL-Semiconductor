"""PRD-004: one fixture checks a multi-line spec range -> RTL and RTL -> spec lookup (requires Playwright and Edge)."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
from viewer_helpers import enable_follow, show_candidate

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/async_fifo"
# ANC-SPEC-001 / ANC-SPEC-007 span two source lines each (heading + body).
SPEC_LINES = {"REQ-AF-001": [22, 23], "REQ-AF-002": [24, 25], "REQ-AF-007": [34, 35]}
MARK_LINES = "els=>[...new Set(els.map(e=>Number(e.closest('[data-line]').dataset.line)))].sort((a,b)=>a-b)"


def marked_lines(page, pane):
    return page.locator(f"#{pane} mark").evaluate_all(MARK_LINES)


def main():
    with local_server(FIXTURE) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)

            # Spec -> RTL: a two-line spec range is highlighted on every line it covers.
            page.locator("#jump").select_option("REQ-AF-001")
            enable_follow(page)
            show_candidate(page)
            expect(page.locator("#rtl mark").first).to_be_attached()
            assert marked_lines(page, "spec") == SPEC_LINES["REQ-AF-001"], marked_lines(page, "spec")
            expect(page.locator("#spec mark").filter(has_text="REQ-AF-001")).to_have_count(1)
            expect(page.locator("#spec mark").filter(has_text="w_ready && wr_en")).to_have_count(1)
            assert page.locator("#rtl mark").first.inner_text() == "assign wr_accept = w_ready && wr_en && !full;"
            rtl_line = marked_lines(page, "rtl")
            assert len(rtl_line) == 1

            # RTL -> spec: clicking the RTL mark lists every requirement that points at it.
            page.evaluate("window.getSelection().removeAllRanges()")
            page.locator("#rtl mark").first.click()
            expect(page.locator("#status button[data-id]")).to_have_count(2)
            reverse = page.locator("#status button[data-id]")
            assert sorted(reverse.evaluate_all("els=>els.map(e=>e.dataset.id)")) == ["REQ-AF-001", "REQ-AF-007"]
            assert marked_lines(page, "spec") == SPEC_LINES["REQ-AF-001"]

            # Choosing the other requirement from the reverse lookup moves the spec highlight
            # to that requirement's two lines while the clicked RTL line stays highlighted.
            page.locator('#status button[data-id="REQ-AF-007"]').click()
            page.wait_for_function("id=>document.querySelector('#jump').value===id", arg="REQ-AF-007")
            expect(page.locator("#spec mark").first).to_be_attached()
            assert marked_lines(page, "spec") == SPEC_LINES["REQ-AF-007"], marked_lines(page, "spec")
            # Candidate preview is per-selection opt-in, so it is re-enabled for the new requirement.
            show_candidate(page)
            expect(page.locator("#rtl mark").first).to_be_attached()
            assert rtl_line[0] in marked_lines(page, "rtl")

            # Negative: requirements that are not selected leave their lines unmarked.
            assert not set(SPEC_LINES["REQ-AF-002"]) & set(marked_lines(page, "spec"))
            assert not set(SPEC_LINES["REQ-AF-001"]) & set(marked_lines(page, "spec"))
            assert not errors, errors
        finally:
            browser.close()
    print("Multi-line spec / RTL reverse highlight: PASS")


if __name__ == "__main__":
    main()
