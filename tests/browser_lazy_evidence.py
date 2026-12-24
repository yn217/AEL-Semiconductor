"""Check deferred evidence tools and their first/repeated activation in a browser."""
import argparse
from playwright.sync_api import sync_playwright


def check(url, channel):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            errors, requests = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: requests.append(request.url.split("?")[0]))
            page.goto(url, wait_until="domcontentloaded", timeout=120000)
            page.locator("#spec .raw, #spec .row").first.wait_for(timeout=30000)
            modules = ("matrix.js", "timing-view.js", "waveform.js", "eda.js", "uvm.js", "diagram.js", "sva.js")
            assert not any(path.endswith("/" + module) for path in requests for module in modules)
            for label in ("検証表", "Timing Chart", "波形 VCD", "EDA 制約", "UVM 構造", "回路図"):
                for _ in range(2):
                    menu = page.locator("details").filter(has=page.locator("#evidence-commands")).last
                    # This test exercises tool activation, independently of
                    # disclosure focus restoration after closing a dialog.
                    menu.evaluate("(element) => element.open = true")
                    page.locator("#evidence-commands").get_by_role("button", name=label, exact=True).click()
                    dialog = page.locator("dialog[open]").last
                    dialog.wait_for(timeout=30000)
                    dialog.evaluate("(dialog) => dialog.close()")
            page.locator("#right-kind").select_option("sva")
            page.locator("details").filter(has=page.locator("#sva-structure")).last.locator("summary").first.click()
            page.locator("#sva-structure").click()
            dialog = page.get_by_role("dialog", name="SVA 構造")
            dialog.wait_for(timeout=30000)
            dialog.evaluate("(dialog) => dialog.close()")
            assert not errors, errors
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--channel")
    args = parser.parse_args()
    check(args.url, args.channel)
    print("Deferred evidence tools: PASS")
