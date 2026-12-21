"""Exercise local AI question target selection without sending data externally."""
import json
from browser_pattern_sections import fixture_server, sync_playwright


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            errors = []
            failed = []
            page.on("response", lambda response: failed.append((response.status, response.url)) if response.status >= 400 else None)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator("#ai-dock-toggle").click()
            dock = page.locator("#ai-review-dock")
            verified = dock.locator("fieldset label").filter(has_text="verified_by").first
            try:
                verified.wait_for(timeout=10000)
            except Exception:
                print(ascii(dock.inner_text()), failed)
                raise
            target = verified.locator("input").get_attribute("data-target")
            verified.locator("input").check()
            dock.get_by_text("テスト・SVA関連付けを取得").click()
            support = dock.locator("fieldset label").filter(has_text="observed_by").first
            support.wait_for()
            support_id = support.locator("input").get_attribute("data-target")
            support.locator("input").check()
            dock.locator("textarea").fill("検証条件を確認してください")
            dock.get_by_text("質問の保存内容を確認").click()
            preview = dock.locator("details pre").last
            preview.wait_for()
            bundle = json.loads(preview.inner_text())
            assert target in bundle["targetRefs"]
            assert support_id in bundle["targetRefs"]
            assert any(p["traceId"] == target for p in bundle["verificationPatterns"])
            verified.locator("input").uncheck()
            dock.get_by_text("質問の保存内容を確認").click()
            preview.wait_for()
            updated = json.loads(preview.inner_text())
            assert target not in updated["targetRefs"] and support_id not in updated["targetRefs"]
            assert not errors, errors
        finally:
            browser.close()


if __name__ == "__main__":
    main()
