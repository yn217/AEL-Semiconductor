"""Periodic queue refresh must preserve the user's current input focus."""
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server


def main():
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            reads = []

            def respond(route):
                path = route.request.url
                if "/planner-workbench?" in path:
                    data = dict(available=True, meta=dict(planId="P", expected=1, shardCount=1),
                                storedShards=1, stats=dict(tasks=1, blocked=0, primaryTokens=0,
                                supplementaryTokens=0, outputTokens=0),
                                items=[dict(id="T", status="PLANNED", shard="S")],
                                total=1, nextOffset=None)
                elif "/run-queue?" in path:
                    reads.append(path)
                    data = dict(initialized=True, counts=dict(READY=1), total=1, offset=0,
                                location=dict(position=1), nextOffset=None,
                                items=[dict(task_id="T", state="READY", priority=1, attempts=0)])
                else:
                    data = dict(shardDigest="S", initialized=False)
                route.fulfill(json=dict(data=data))

            for pattern in ("**/api/v1/planner-workbench?*", "**/api/v1/run-workbench?*",
                            "**/api/v1/run-queue?*"):
                page.route(pattern, respond)
            page.goto(url, wait_until="domcontentloaded", timeout=120000)
            page.locator("#ai-planner-open").evaluate("(button) => button.click()")
            planner = page.get_by_role("dialog", name="AIタスク計画")
            planner.locator("tbody tr").first.click()
            planner.locator("[data-queue-panel]").evaluate(
                "(panel) => { panel.parentElement.open = true; panel.open = true }")
            planner.locator("[data-queue-locate]").click()
            expect(planner.locator('[data-queue-focus="T"]')).to_be_focused()
            planner.locator("[data-queue-follow]").check()
            reason = planner.locator("[data-run-reason]")
            reason.fill("editing")
            reason.focus()
            before = len(reads)
            page.wait_for_function("() => document.querySelector('[data-queue-count]').textContent.includes('READY')")
            page.wait_for_timeout(5500)
            assert len(reads) > before, "queue polling did not run"
            expect(reason).to_be_focused()
            expect(reason).to_have_value("editing")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
