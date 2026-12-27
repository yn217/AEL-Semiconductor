"""Review one local candidate in an isolated FIFO project."""
from pathlib import Path
import copy
import json
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        table_path = project / 'analysis/decision-table-preview.json'
        table = json.loads(table_path.read_text(encoding='utf8'))
        competing = copy.deepcopy(table['rules'][0])
        competing['id'] = 'RESET-FULL-CONFLICT'
        competing['selector']['occ'] = ['full']
        competing['expectations']['wr_accept']['value']['value'] = '1'
        table['rules'].append(competing)
        table_path.write_text(json.dumps(table, ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.locator("details:has(#decision-preview-open) > summary").click()
                        page.locator("#decision-preview-open").click()
                        dialog = page.get_by_role("dialog", name="決定表の候補評価")
                        expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
                        expect(dialog.locator('thead th').nth(0)).to_have_text('ケース ID')
                        expect(dialog.locator('thead th').nth(1)).to_have_text('仕様の記述状態')
                        expect(dialog.locator('tbody [tabindex="0"]')).to_have_count(1)
                        first_cell = dialog.locator('tbody tr').first.locator('td').first
                        first_cell.click()
                        page.keyboard.press('ArrowRight')
                        expect(dialog.locator('tbody tr').first.locator('td').nth(1)).to_be_focused()
                        page.keyboard.press('Enter')
                        expect(dialog.locator('[data-detail]')).not_to_be_empty()
                        page.keyboard.press('Escape')
                        case_id = dialog.locator('tbody tr').first.get_attribute('data-case-id')
                        dialog.locator('[data-search]').fill(case_id)
                        dialog.locator('[data-search-form] button[type=submit]').click()
                        expect(dialog.locator('tbody tr')).to_have_count(1)
                        expect(dialog.locator('tbody tr td').first).to_have_attribute('aria-label', case_id)
                        dialog.locator('[data-search-clear]').click()
                        expect(dialog.locator('tbody tr')).to_have_count(20)
                        dialog.locator('tbody td button').first.click()
                        expect(dialog.locator('[data-detail]')).not_to_be_empty()
                        page.keyboard.press('Escape')
                        expect(dialog).to_be_visible()
                        expect(dialog.locator('[data-detail]')).to_be_empty()
                        sticky = dialog.locator('.decision-scroll').evaluate("""el => {
                          const oldWidth=el.style.width
                          el.style.width='450px'
                          const first=el.querySelector('tbody tr td')
                          const second=first.nextElementSibling
                          const before=[first.getBoundingClientRect().left,second.getBoundingClientRect().left]
                          el.scrollLeft=el.scrollWidth
                          const scroll=el.scrollLeft
                          const after=[first.getBoundingClientRect().left,second.getBoundingClientRect().left]
                          el.scrollLeft=0
                          el.style.width=oldWidth
                          return {before,after,scroll}
                        }""")
                        assert sticky['scroll'] > 0 and all(abs(a-b) <= 1 for a,b in
                            zip(sticky['before'], sticky['after'])), sticky
                        dialog.locator('tbody td button').first.click()
                        axis = dialog.locator('[data-axis]')
                        axis.select_option(index=0)
                        current_value = dialog.locator('tbody tr').first.locator('td').nth(2).inner_text()
                        other = dialog.locator('#decision-values option').evaluate_all(
                            '(options, current) => options.map(o=>o.value).find(v=>v!==current)', current_value)
                        assert other
                        dialog.locator('[data-value]').fill(other)
                        dialog.locator('[data-add]').click()
                        expect(dialog.locator('[data-detail]')).to_contain_text('現在のフィルタまたはページの表示範囲外')
                        dialog.locator('[data-clear]').click()
                        expect(dialog.locator('[data-detail]')).not_to_contain_text('現在のフィルタまたはページの表示範囲外')
                        # Locate the reset/full case by its axis values, independent of row ordering.
                        row = dialog.locator('tbody tr').filter(has=page.locator('td:text-is("full")')).filter(
                            has=page.locator('td:text-is("0")')).first
                        row.locator('td button').first.click()
                        compare = dialog.get_by_role('button', name='この出力の規則・根拠を比較')
                        expect(compare).to_be_visible()
                        compare.click()
                        comparison = page.get_by_role('dialog', name='適用規則の比較')
                        expect(comparison.locator('[data-cards] section')).to_have_count(2)
                        expect(comparison.locator('[data-cards] section pre').first).to_be_visible()
                        expect(comparison.locator('[data-cards] section pre').first).to_contain_text('wr_accept')
                        comparison.get_by_role('button', name='閉じる').click()
                        cell = dialog.locator("tbody td button").first
                        expect(cell).to_be_visible(timeout=30000)
                        cell.click()
                        dialog.locator("[data-detail] button", has_text="規則をレビュー").first.click()
                        review = page.get_by_role("dialog", name="決定規則の候補レビュー")
                        expect(review.locator("[data-rule] pre")).to_be_visible()
                        expect(review.locator("[data-anchors] pre").first).to_be_visible()
                        review.locator("[data-reviewer]").fill("test-reviewer")
                        review.locator("[data-reason]").fill("Fixture source comparison")
                        review.locator("[data-approve]").click()
                        expect(review).not_to_be_visible()
                        expect(dialog.locator("tbody td button").first).to_contain_text("記述あり")
                        assert (project / ".sael-workbench/decision-rule-reviews.sqlite").is_file()
                        dialog.locator('[data-edit]').click()
                        editor = page.get_by_role('dialog', name='決定表のローカル候補編集')
                        partitions = editor.locator('[data-editor-form] textarea').first
                        expect(partitions).to_be_visible()
                        partitions.fill(partitions.input_value() + '\nextra')
                        editor.get_by_label('改名する区分').select_option('0')
                        editor.get_by_label('新しい区分 ID').fill('low')
                        editor.get_by_role('button', name='区分 ID を改名して規則に反映').click()
                        assert 'low' in editor.locator('[data-editor-form] textarea').first.input_value().splitlines()
                        editor.locator('[data-reason]').fill('Compare added partition')
                        editor.locator('[data-save]').click()
                        expect(editor).not_to_be_visible()
                        dialog.locator('[data-diff]').click()
                        diff = page.get_by_role('dialog', name='決定表候補の差分')
                        expect(diff.locator('[data-content]')).to_contain_text('追加座標')
                        expect(diff.locator('[data-content]')).to_contain_text('extra')
                        expect(diff.locator('[data-content]')).to_contain_text('基準版の承認 1 件')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
