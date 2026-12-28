"""#17: Forward during a pending Back access check supersedes the old restore."""
import argparse
from pathlib import Path
from time import monotonic

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    with local_server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url)
            page.locator("#spec .raw").first.wait_for(state="attached", timeout=60000)
            jump = page.locator("#jump")
            jump.select_option("REQ-FIFO-002")
            jump.select_option("REQ-FIFO-003")
            expect(jump).to_have_value("REQ-FIFO-003")
            held = []

            def hold(route):
                held.append((route, route.fetch()))

            page.route("**/api/v1/snapshots/current?*", hold)
            page.go_back(wait_until="commit")
            deadline = monotonic() + 10
            while not held and monotonic() < deadline:
                page.wait_for_timeout(50)
            assert held, "Back must start an access check"
            page.go_forward(wait_until="commit")
            page.wait_for_function("() => new URLSearchParams(location.hash.slice(1)).get('req') === 'REQ-FIFO-003'")
            for route, response in held:
                try:
                    route.fulfill(response=response)
                except Exception as error:
                    if "already handled" not in str(error) and "aborted" not in str(error).lower():
                        raise
            page.evaluate("() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            expect(jump).to_have_value("REQ-FIFO-003")
            assert page.evaluate("() => new URLSearchParams(location.hash.slice(1)).get('req')") == "REQ-FIFO-003"
            if args.out:
                page.screenshot(path=str(args.out / "history-forward-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(args.out / "history-forward-light.png"))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
