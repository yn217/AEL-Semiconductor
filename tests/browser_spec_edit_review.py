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
                    browser = pw.chromium.launch(headless=True, executable_path=executable)
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 900})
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
                        details = editor.locator("details").filter(has_text="構造化メモ")
                        details.locator("summary").click()
                        editor.get_by_label("要求 IDの状態").select_option("value")
                        editor.get_by_label("要求 IDの値").fill("REQ-DRAFT")
                        editor.get_by_role("button", name="変換内容を確認").click()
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
                        review.locator("[data-action]").select_option("approve")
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
