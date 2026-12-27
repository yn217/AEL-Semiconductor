"""Focused browser smoke for saved specification draft recovery."""
import json

from playwright.sync_api import sync_playwright, expect
from browser_pattern_sections import fixture_server


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.set_default_timeout(8000)
            launch = page.get_by_role("button", name="仕様書作成エディタ", exact=True, include_hidden=True)

            def open_editor():
                launch.evaluate("(button) => button.click()")
                picker = page.get_by_role("dialog").filter(has_text="仕様原文を選択")
                expect(picker).to_be_visible()
                picker.get_by_role("button", name="編集を開始").click()
                dialog = page.locator("#spec-editor-dialog")
                expect(dialog).to_be_visible()
                return dialog

            dialog = open_editor()
            row = dialog.locator('[data-element-id][data-editable="true"]').first
            row.click()
            dialog.get_by_role("button", name="原文を編集").click()
            dialog.get_by_label("選択した原文の置換候補").fill("Draft recovery smoke")
            dialog.get_by_role("button", name="Draft に反映").click()
            dialog.get_by_role("button", name="閉じる").click()
            with page.expect_download() as download:
                dialog.get_by_role("button", name="Draft を保存").click()
            saved = json.loads(download.value.path().read_text(encoding="utf-8"))
            expect(dialog).to_have_count(0)

            dialog = open_editor()
            field = dialog.get_by_label("保存した Draft を再開")
            stale = dict(saved, baseSnapshotId="old-snapshot")
            field.set_input_files(dict(name="stale.json", mimeType="application/json",
                                       buffer=json.dumps(stale).encode()))
            expect(dialog.get_by_role("alert")).to_contain_text("対象または版が一致しません")
            expect(dialog.locator('[data-draft]')).to_contain_text("editing")
            dialog.get_by_label("保存した Draft を再開").set_input_files(
                dict(name="saved.json", mimeType="application/json", buffer=json.dumps(saved).encode()))
            expect(dialog.locator('[data-draft]')).to_contain_text("dirty")
            expect(dialog.locator('[data-action="diff"]')).to_be_visible()
            dialog.locator('[data-action="diff"]').click()
            expect(dialog).to_contain_text("Draft recovery smoke")
            assert not errors, errors
        finally:
            browser.close()


if __name__ == "__main__":
    main()
