"""#16 / PRD-005,006: REQ-FIFO-003 resolves to several non-contiguous RTL ranges; each shows its count, role and reason,
and the left (specification) selection survives switching the right pane between RTL, pattern and SVA."""
from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server

EXPECTED = {
    "ANC-RTL-WR-ACCEPT": "assign wr_accept = rst_n && wr_en && !full;",
    "ANC-RTL-WR-GUARD": "end else if (wr_accept) begin",
    "ANC-RTL-WR-MEM": "mem[wr_ptr] <= wr_data;",
    "ANC-RTL-WR-PTR": "wr_ptr <= next_ptr(wr_ptr);",
}


def settle(page):
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 860})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state="attached")
            page.locator("#jump").select_option("REQ-FIFO-003")
            page.locator("#right-kind").select_option("rtl")

            links = page.locator("#links button[data-id]")
            expect(links).to_have_count(len(EXPECTED))
            ids = links.evaluate_all("els => els.map(e => e.dataset.id)")
            assert set(ids) == set(EXPECTED), ids
            labels = links.evaluate_all("els => els.map(e => e.textContent)")
            total = len(EXPECTED)
            lines = []
            for index, label in enumerate(labels):
                assert f"{index + 1}/{total}" in label, label
                assert "implementation" in label, label
                assert "子要求経由" in label, label
                lines.append(int(label.split(" L")[1].split(" ")[0]))
            assert len(set(lines)) == total, lines
            ordered = sorted(lines)
            assert any(b - a > 1 for a, b in zip(ordered, ordered[1:])), f"ranges must be non-contiguous: {lines}"

            for anchor, text in EXPECTED.items():
                page.locator(f'#links button[data-id="{anchor}"]').click()
                expect(page.locator("#rtl mark").filter(has_text=text)).to_have_text(text)

            reasons = page.locator("#links button.link-reason")
            expect(reasons).to_have_count(total)
            dialog = page.locator("dialog[open]")
            for index in range(total):
                reasons.nth(index).click()
                article = dialog.locator("[data-reasons] article").first
                article.wait_for()
                heading = article.locator("strong").inner_text()
                reason = article.locator("p").inner_text()
                assert "implementation" in heading and "REQ-FIFO-003" in heading, heading
                assert reason.strip() and "取得できませんでした" not in reason, reason
                dialog.locator("button").first.click()
                expect(page.locator("dialog[open]")).to_have_count(0)

            selected = page.locator("#spec .raw.selected")
            expect(selected.first).to_be_attached()
            before = selected.evaluate_all("els => els.map(e => e.textContent)")
            for kind in ("pattern", "sva", "pattern", "rtl", "sva"):
                page.locator("#right-kind").select_option(kind)
                settle(page)
                assert page.locator("#jump").input_value() == "REQ-FIFO-003"
                after = page.locator("#spec .raw.selected").evaluate_all("els => els.map(e => e.textContent)")
                assert after == before, (kind, before, after)
            assert not errors, errors
            print("REQ-FIFO-003 multi-range trace check passed")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
