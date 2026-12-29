"""Headless GUI-007/008 smoke test against an isolated copy of the FIFO project."""
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def open_command(page, name):
    button = page.locator("button").filter(has_text=name)
    button.wait_for(state="attached", timeout=30000)
    menu = page.locator("details").filter(has=button)
    for item in reversed(menu.all()):
        if not item.evaluate("e => e.open"):
            item.locator("summary").first.click()
    button.click()


def main():
    with TemporaryDirectory() as temp:
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp) / "fifo",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    executable = os.environ.get("CHROMIUM_EXECUTABLE")
                    browser = pw.chromium.launch(headless=True, **(
                        {"executable_path": executable} if executable else {"channel": "msedge"}))
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 900})
                        page.on("pageerror", lambda error: print("Browser error:", error, flush=True))
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        open_command(page, "仕様書作成エディタ")
                        picker = page.locator("dialog[open]").filter(has=page.locator("[data-open]"))
                        picker.locator("[data-open]").click()
                        editor = page.locator("#spec-editor-dialog")
                        expect(editor).to_be_visible()
                        anchors = editor.locator('[data-element-id][data-editable="true"]')
                        anchors.first.click()
                        editor.get_by_role("button", name="選択原文の関連要求を表示").click()
                        expect(editor.get_by_role("heading", name="選択原文の関連要求")).to_be_visible()
                        editor.locator('[data-action="add"]').click()
                        editor.get_by_label("選択した原文の置換候補").fill("FIFO の仕様候補")
                        editor.get_by_text('構造化メモから Markdown を作成', exact=True).click()
                        editor.get_by_text('数値の幅と上下限を確認', exact=True).click()
                        editor.get_by_label('幅 (bit)', exact=True).fill('8')
                        editor.get_by_label('符号', exact=True).select_option('unsigned')
                        editor.get_by_label('幅の単位', exact=True).fill('byte')
                        editor.get_by_label('上下限の単位', exact=True).fill('byte')
                        editor.get_by_label('下限', exact=True).fill('0')
                        editor.get_by_label('上限', exact=True).fill('256')
                        editor.get_by_role('button', name='境界をプレビュー').click()
                        expect(editor.get_by_role('button', name='幅欄をプレビュー内容で置換')).to_be_disabled()
                        editor.get_by_label('上限', exact=True).fill('255')
                        editor.get_by_role('button', name='境界をプレビュー').click()
                        expect(editor.get_by_role('button', name='幅欄をプレビュー内容で置換')).to_be_enabled()
                        if os.environ.get("SAEL_SCREENSHOT_DIR"):
                            directory = Path(os.environ["SAEL_SCREENSHOT_DIR"])
                            directory.mkdir(parents=True, exist_ok=True)
                            editor.get_by_text('数値の幅と上下限を確認', exact=True).evaluate(
                                "e => e.parentElement.scrollIntoView({block:'center'})")
                            page.screenshot(path=str(directory / "spec-numeric-preview-dark.png"))
                            page.locator('#theme').evaluate('e => e.click()')
                            page.screenshot(path=str(directory / "spec-numeric-preview-light.png"))
                        editor.get_by_role('button', name='幅欄をプレビュー内容で置換').click()
                        expect(editor.get_by_label('数値・単位・幅の値')).to_have_value(
                            __import__('re').compile('8 bit.*255'))
                        editor.get_by_label("要求 IDの状態").select_option("value")
                        editor.get_by_label("要求 IDの値").fill("REQ-DRAFT")
                        editor.get_by_role("button", name="変換内容を確認").click()
                        expect(editor.locator('pre').filter(has_text='変更項目').first).to_contain_text('REQ-DRAFT')
                        if os.environ.get("SAEL_STRUCTURED_SCREENSHOT_DIR"):
                            directory = Path(os.environ["SAEL_STRUCTURED_SCREENSHOT_DIR"])
                            directory.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(directory / "structured-preview-dark.png"))
                            page.locator('#theme').evaluate('e => e.click()')
                            page.screenshot(path=str(directory / "structured-preview-light.png"))
                        editor.get_by_role("button", name="編集欄に反映").click()
                        expect(editor.get_by_label("選択した原文の置換候補")).to_have_value(
                            __import__("re").compile("REQ-DRAFT"))
                        editor.get_by_role("button", name="Draft に反映").click()
                        expect(editor.locator("[data-draft]")).to_contain_text("dirty")
                        editor.locator('[data-action="validate"]').click()
                        expect(editor.locator("[data-draft]")).to_contain_text("review_ready", timeout=15000)
                        editor.get_by_role("button", name="閉じる").click()
                        editor.get_by_role("button", name="破棄").click()
                        open_command(page, "仕様レビュー")
                        review = page.locator("dialog[open]").filter(has=page.locator("[data-save-next]"))
                        review.locator("[data-obligation]").first.wait_for()
                        separator = review.get_by_role("separator", name="比較ペイン 1 と 2 の境界").first
                        expect(separator).to_be_visible()
                        separator.focus()
                        before = separator.get_attribute("aria-valuenow")
                        separator.press("ArrowRight")
                        expect(separator).to_have_attribute("aria-orientation", "vertical")
                        assert separator.get_attribute("aria-valuenow") != before
                        box = separator.bounding_box()
                        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + min(20, box["height"] / 2))
                        page.mouse.down()
                        page.mouse.move(box["x"] + box["width"] / 2 + 35, box["y"] + min(20, box["height"] / 2), steps=4)
                        page.mouse.up()
                        resized = separator.get_attribute("aria-valuenow")
                        review.get_by_role("button", name="上下分割").first.click()
                        expect(separator).to_have_attribute("aria-orientation", "horizontal")
                        vertical_before = separator.get_attribute("aria-valuenow")
                        separator.focus()
                        separator.press("ArrowDown")
                        assert separator.get_attribute("aria-valuenow") != vertical_before, separator.evaluate(
                            "e => [e.previousElementSibling?.getBoundingClientRect().height,e.nextElementSibling?.getBoundingClientRect().height,e.getAttribute('aria-valuenow')]")
                        review.get_by_role("button", name="左右分割").first.click()
                        expect(separator).to_have_attribute("aria-valuenow", resized)
                        if os.environ.get("SAEL_SPLIT_SCREENSHOT_DIR"):
                            directory = Path(os.environ["SAEL_SPLIT_SCREENSHOT_DIR"])
                            directory.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(directory / "split-dark.png"))
                            page.locator('#theme').evaluate('e => e.click()')
                            page.screenshot(path=str(directory / "split-light.png"))
                        review.locator("[data-action]").select_option("approve")
                        expect(review.locator("[data-save]")).to_be_disabled()
                        for check in review.locator('[data-basis-check]').all():
                            anchor = check.get_attribute('data-basis-check')
                            review.get_by_role('button', name=anchor + ' を比較').click()
                            expect(check).to_be_enabled()
                            check.check()
                        if os.environ.get("SAEL_SCREENSHOT_DIR"):
                            directory = Path(os.environ["SAEL_SCREENSHOT_DIR"])
                            directory.mkdir(parents=True, exist_ok=True)
                            review.locator('[aria-label="原文根拠"]').evaluate(
                                'e => { e.scrollTop=0; e.closest("[data-detail]").scrollTop=0 }')
                            page.screenshot(path=str(directory / "spec-basis-review-dark.png"))
                            page.locator('#theme').evaluate('e => e.click()')
                            page.screenshot(path=str(directory / "spec-basis-review-light.png"))
                        review.locator("[data-confirm]").check()
                        expect(review.locator("[data-save]")).to_be_enabled(timeout=15000)
                        with page.expect_response(lambda r: r.request.method == "POST" and
                                                   "/api/v1/spec-review" in r.url) as response:
                            review.locator("[data-save]").click()
                        assert response.value.status == 200, response.value.text()
                        expect(review.locator("[data-status]")).to_contain_text("記録しました")
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print("GUI-007/008 headless editing and review: PASS")


if __name__ == "__main__":
    main()
