"""Focused browser checks for comparison acceptance IDs. Run one case at a time."""
import argparse

from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server


def click_command(page, selector):
    target = page.locator(selector).first
    if not target.is_visible():
        menu = target.locator("xpath=ancestor::details[1]")
        if menu.count() and not menu.evaluate("el => el.open"):
            menu.locator("summary").click()
    target.click()


def check_requirement(page):
    page.locator("#jump").select_option("REQ-FIFO-003")
    expect(page.locator("#status")).to_contain_text("REQ-FIFO-003")
    expect(page.locator("#spec .raw.selected").first).to_be_attached()
    expect(page.locator("#links button[data-id]").first).to_be_visible()
    page.locator("#links button[data-id]").first.click()
    expect(page.locator("#rtl mark").first).to_be_attached()


def check_multiple_links(page):
    click_command(page, "#source")
    page.locator("#spec [data-id=REQ-FIFO-003]").click()
    links = page.locator("#links button[data-id]")
    expect(links).to_have_count(4)
    ids = links.evaluate_all("els => els.map(e => e.dataset.id)")
    assert len(set(ids)) == len(ids)
    for link in ids:
        page.locator(f'#links button[data-id="{link}"]').click()
        expect(page.locator("#rtl mark").first).to_be_attached()


def check_verification(page):
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#right-kind").select_option("pattern")
    page.locator("#verification [data-id=VP-FIFO-003-03]").click()
    expect(page.locator("#verification .pattern-card.active")).to_have_attribute(
        "data-id", "VP-FIFO-003-03")
    page.locator("#verification .pattern-card.active [data-checkpoint=CP-04]").click()
    page.locator('#verification [data-observed-checkpoint="CP-04"] [data-id^=ANC-SVA]').first.click()
    expect(page.locator("#right-kind")).to_have_value("sva")
    page.locator("#pattern-back").click()
    expect(page.locator("#verification [data-checkpoint=CP-04][aria-pressed=true]")).to_have_count(1)


CHECKS = {"AT-001": check_requirement, "AT-003": check_multiple_links,
          "AT-004": check_verification}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CHECKS, required=True)
    args = parser.parse_args()
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 860})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state="attached")
            CHECKS[args.case](page)
            assert not errors, errors
            print(f"{args.case}: focused browser check passed")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
