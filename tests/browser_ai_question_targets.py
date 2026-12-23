"""AI dock is a read-only judgment list: no input controls and no network requests from the dock."""
from browser_pattern_sections import fixture_server, sync_playwright

EMIT = """async () => {
  const s = await (await fetch('/api/snapshot')).json()
  const id = document.querySelector('#jump').value
  window.dispatchEvent(new CustomEvent('sael:ai-review', {detail: {snapshotId: s.snapshotId, profileId: s.profileId,
    requirementId: id, targetId: 'T-1', inputDigest: 'd1', modelId: 'm1', verdict: 'supported', summary: 'List only candidate',
    limitations: ['入力版のみ'], findings: [{artifactId: 'a', span: {startLine: 2, endLine: 3}, severity: 'low',
      category: 'c', issue: 'issue-x', quote: 'quote-x', impact: 'i'}]}}))
}"""


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.wait_for_function("() => document.querySelector('#jump') && document.querySelector('#jump').value")
            page.locator("#ai-dock-toggle").click()
            dock = page.locator("#ai-review-dock")
            dock.wait_for()
            requests = []
            page.on("request", lambda request: requests.append((request.method, request.url)))
            page.evaluate(EMIT)
            dock.get_by_text("List only candidate").wait_for()
            text = dock.inner_text()
            assert "issue-x" in text and "quote-x" in text and "a L2–3" in text, text
            assert dock.locator("textarea, input[type=file], input[type=text], form, a[download]").count() == 0
            for label in ("質問の保存内容を確認", "回答 JSON", "判断候補に追加", "質問に含める関連付け"):
                assert label not in text, label
            assert dock.locator("button").count() > 0
            for header_button in ("右", "下", "最大化"):
                dock.get_by_role("button", name=header_button, exact=True).click()
            dock.get_by_role("button", name="対象を固定中", exact=True).count()
            outside = [r for r in requests if "/api/v1/ai-" in r[1] or "question-targets" in r[1] or r[0] != "GET"]
            assert not outside, outside
            assert not errors, errors
            print("AI dock list only: PASS")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
